import asyncio
import logging

import pytest

from app.shared.config import Settings
from app.worker import run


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
