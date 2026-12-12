import asyncio
import logging
import time
from typing import cast

import pytest

from app.modules.notifications.application.processor import BatchResult, OutboxProcessor
from app.shared.config import Settings
from app.worker import run, run_loop


def test_el_worker_se_detiene_de_forma_ordenada(unreachable_settings: Settings) -> None:
    async def scenario() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(run(unreachable_settings, stop))
        await asyncio.sleep(0.2)
        assert not task.done(), "un ciclo fallido no debe tumbar el worker"
        stop.set()
        await asyncio.wait_for(task, timeout=2)

    asyncio.run(scenario())


def test_con_la_base_caida_el_worker_avisa_sin_traza(
    unreachable_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    async def scenario() -> None:
        stop = asyncio.Event()
        task = asyncio.create_task(run(unreachable_settings, stop))
        await asyncio.sleep(0.2)
        stop.set()
        await asyncio.wait_for(task, timeout=2)

    with caplog.at_level(logging.INFO, logger="app.worker"):
        asyncio.run(scenario())
    warnings = [r for r in caplog.records if r.getMessage() == "worker_database_unavailable"]
    assert warnings
    assert all(r.exc_info is None for r in warnings)
    assert not [r for r in caplog.records if r.getMessage() == "worker_cycle_failed"]


class ScriptedProcessor:
    """Dos lotes llenos y luego un error que no es de la base; al fallar pide detenerse."""

    def __init__(self, stop: asyncio.Event, batch_size: int) -> None:
        self.stop, self.batch_size, self.calls = stop, batch_size, 0

    async def run_batch(self, limit: int) -> BatchResult:
        self.calls += 1
        if self.calls <= 2:
            return BatchResult(processed=limit, by_status={"sent": limit})
        self.stop.set()
        raise RuntimeError("fallo inesperado")


def test_con_lotes_llenos_no_espera_y_un_error_no_lo_tumba(
    unreachable_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings = unreachable_settings.model_copy(
        update={"worker_poll_seconds": 30.0, "worker_batch_size": 3}
    )

    async def scenario() -> int:
        stop = asyncio.Event()
        processor = ScriptedProcessor(stop, settings.worker_batch_size)
        await asyncio.wait_for(
            run_loop(cast(OutboxProcessor, processor), settings, stop), timeout=5
        )
        return processor.calls

    started = time.monotonic()
    with caplog.at_level(logging.INFO, logger="app.worker"):
        calls = asyncio.run(scenario())
    # Con la cola llena pide el siguiente lote de inmediato, sin esperar los 30 segundos.
    assert calls == 3 and time.monotonic() - started < 5
    cycles = [r for r in caplog.records if r.getMessage() == "worker_cycle"]
    assert [getattr(r, "processed", None) for r in cycles] == [3, 3]
    failed = [r for r in caplog.records if r.getMessage() == "worker_cycle_failed"]
    assert len(failed) == 1 and failed[0].exc_info is not None
