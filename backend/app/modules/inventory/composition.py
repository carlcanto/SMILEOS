from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.infrastructure.recorder import SqlAuditRecorder
from app.modules.inventory.application.use_cases import (
    ArchiveItem,
    CreateItem,
    GetItem,
    GetSummary,
    InventoryDeps,
    ListItems,
    ListMovements,
    RecordMovement,
    UpdateItem,
)
from app.modules.inventory.infrastructure.repositories import SqlInventoryRepository
from app.shared.infrastructure import SqlUnitOfWork, SystemClock
from app.shared.ports import Clock

_CLOCK = SystemClock()


class Inventory:
    """Fábrica de los casos de uso de una petición."""

    def __init__(self, session: AsyncSession, timezone: str, clock: Clock | None = None) -> None:
        self._deps = InventoryDeps(
            repo=SqlInventoryRepository(session),
            audit=SqlAuditRecorder(session),
            uow=SqlUnitOfWork(session),
            clock=clock or _CLOCK,
            timezone=timezone,
        )

    def create(self) -> CreateItem:
        return CreateItem(self._deps)

    def get(self) -> GetItem:
        return GetItem(self._deps)

    def find(self) -> ListItems:
        return ListItems(self._deps)

    def update(self) -> UpdateItem:
        return UpdateItem(self._deps)

    def archive(self) -> ArchiveItem:
        return ArchiveItem(self._deps)

    def move(self) -> RecordMovement:
        return RecordMovement(self._deps)

    def movements(self) -> ListMovements:
        return ListMovements(self._deps)

    def summary(self) -> GetSummary:
        return GetSummary(self._deps)
