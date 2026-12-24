"""Proceso ``worker``: misma imagen que la API, otro comando (``python -m app.worker``).

Cada ciclo procesa la cola ``notification_outbox`` (ADR-0003, ADR-0012): toma los mensajes
vencidos con ``FOR UPDATE SKIP LOCKED``, los entrega por cada canal y reintenta con espera
creciente los que fallan. Se detiene de forma ordenada ante SIGTERM o SIGINT.
"""

import asyncio
import logging
import signal

from app.modules.notifications.application.processor import OutboxProcessor
from app.modules.notifications.composition import make_processor
from app.shared.clinic_time import set_clinic_timezone
from app.shared.config import Settings, get_settings
from app.shared.db import create_session_factory, engine_for
from app.shared.errors import is_database_unavailable
from app.shared.logging import configure_logging

logger = logging.getLogger("app.worker")


async def run_cycle(processor: OutboxProcessor, batch_size: int) -> int:
    """Un ciclo de trabajo: procesa hasta ``batch_size`` mensajes. Devuelve cuántos."""
    batch = await processor.run_batch(batch_size)
    if batch.processed:
        logger.info("worker_cycle", extra={"processed": batch.processed, **batch.by_status})
    return batch.processed


async def run_loop(processor: OutboxProcessor, settings: Settings, stop: asyncio.Event) -> None:
    """Bucle del worker. Lo usan el proceso ``worker`` y la API con ``WORKER_IN_API``."""
    while not stop.is_set():
        processed = 0
        try:
            processed = await run_cycle(processor, settings.worker_batch_size)
        except Exception as error:
            # Un ciclo fallido no debe tumbar el proceso: se reintenta en el siguiente. Con la
            # base caída basta un aviso por ciclo, sin traza, como en la API.
            if is_database_unavailable(error):
                logger.warning(
                    "worker_database_unavailable", extra={"error_type": type(error).__name__}
                )
            else:
                logger.exception("worker_cycle_failed")
        if processed >= settings.worker_batch_size:
            continue  # quedan mensajes: no esperar
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_seconds)
        except TimeoutError:
            continue


async def run(settings: Settings, stop: asyncio.Event) -> None:
    engine = engine_for(settings)
    processor = make_processor(settings, create_session_factory(engine))
    logger.info(
        "worker_started",
        extra={"profile": settings.app_profile, "poll_seconds": settings.worker_poll_seconds},
    )
    try:
        await run_loop(processor, settings, stop)
    finally:
        await engine.dispose()
        logger.info("worker_stopped")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    set_clinic_timezone(settings.clinic_timezone)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    await run(settings, stop)


if __name__ == "__main__":
    asyncio.run(main())
