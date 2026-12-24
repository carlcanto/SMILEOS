"""Punto de entrada de la API: ``uvicorn app.main:create_app --factory``."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.bootstrap import ensure_bootstrap_admin
from app.migrations import upgrade_to_head
from app.modules.agenda.api.router import router as agenda_router
from app.modules.audit.api.router import router as audit_router
from app.modules.clinical.api.router import router as clinical_router
from app.modules.finance.api.router import router as finance_router
from app.modules.identity.api.router import router as identity_router
from app.modules.identity.composition import build_runtime
from app.modules.imaging.api.router import router as imaging_router
from app.modules.inventory.api.router import router as inventory_router
from app.modules.notifications.api.router import router as notifications_router
from app.modules.notifications.composition import make_processor
from app.modules.patients.api.router import router as patients_router
from app.modules.reports.api.router import router as reports_router
from app.shared import health, public_config
from app.shared.body_limit import BodySizeLimitMiddleware
from app.shared.clinic_time import set_clinic_timezone
from app.shared.config import Settings, get_settings
from app.shared.db import create_session_factory, engine_for
from app.shared.domain import DomainError
from app.shared.errors import register_error_handlers
from app.shared.logging import configure_logging, request_id_var
from app.shared.openapi import install_openapi
from app.shared.security_headers import apply_security_headers
from app.shared.storage import SupabaseFileStorage, build_storage
from app.worker import run_loop

logger = logging.getLogger("app.access")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    set_clinic_timezone(settings.clinic_timezone)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = engine_for(settings)
        app.state.settings = settings
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        app.state.identity = build_runtime(settings)
        http_client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
        app.state.storage = build_storage(settings, http_client)
        if isinstance(app.state.storage, SupabaseFileStorage):
            try:
                await app.state.storage.ensure_bucket()
            except DomainError:
                # La API arranca igual; las subidas responderán 503 hasta que se resuelva.
                logger.error("storage_bucket_unavailable")
        if settings.run_migrations_on_start:
            # Alembic usa su propio ciclo de eventos: se ejecuta en un hilo aparte.
            await asyncio.to_thread(upgrade_to_head, settings.database_url)
            logger.info("migrations_applied")
        if await ensure_bootstrap_admin(settings, app.state.identity, app.state.session_factory):
            logger.info("bootstrap_admin_created")
        worker_stop = asyncio.Event()
        worker_task: asyncio.Task[None] | None = None
        if settings.worker_in_api:
            processor = make_processor(settings, app.state.session_factory)
            worker_task = asyncio.create_task(run_loop(processor, settings, worker_stop))
            logger.info("worker_in_api_started")
        logger.info("api_started", extra={"profile": settings.app_profile})
        yield
        if worker_task is not None:
            worker_stop.set()
            await worker_task
        await http_client.aclose()
        await engine.dispose()

    docs = settings.api_docs
    app = FastAPI(
        title="SmileOS API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )

    # Antes que request_context en el código, así queda por dentro: el 413 lleva el id de
    # la petición, las cabeceras de seguridad y su línea en el log de acceso.
    app.add_middleware(
        BodySizeLimitMiddleware, max_upload_bytes=settings.max_upload_mb * 1024 * 1024
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        apply_security_headers(request, response)
        # Solo ruta, método y estado: sin parámetros de consulta ni cuerpo.
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "request_id": request_id,
            },
        )
        return response

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    if settings.trusted_proxies:
        # Va por fuera de todo: así la auditoría, el límite de intentos y los logs ven la
        # IP real del cliente y no la del proxy. Solo se cree a los proxies listados.
        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.trusted_proxies)

    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(public_config.router)
    app.include_router(identity_router)
    app.include_router(patients_router)
    app.include_router(agenda_router)
    app.include_router(clinical_router)
    app.include_router(imaging_router)
    app.include_router(finance_router)
    app.include_router(notifications_router)
    app.include_router(inventory_router)
    app.include_router(reports_router)
    app.include_router(audit_router)
    install_openapi(app)
    return app
