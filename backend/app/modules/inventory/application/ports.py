from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.modules.inventory.domain.entities import Item, ItemCategory, Movement, MovementKind


class InventoryRepository(Protocol):
    async def add_item(self, item: Item) -> None:
        """Lanza ``DomainError('sku_taken')`` si el código ya lo usa un producto activo."""
        ...

    async def save_item(self, item: Item) -> None:
        """Igual que ``add_item`` respecto al código."""
        ...

    async def get_item(self, item_id: UUID, *, lock: bool = False) -> Item | None:
        """Con ``lock`` bloquea la fila hasta el fin de la transacción (registrar un
        movimiento): dos salidas a la vez no pueden dejar existencias negativas."""
        ...

    async def find_items(
        self,
        *,
        search: str | None,
        category: ItemCategory | None,
        include_archived: bool,
    ) -> list[Item]: ...

    async def add_movement(self, movement: Movement) -> None: ...

    async def find_movements(
        self,
        *,
        item_id: UUID | None,
        kind: MovementKind | None,
        since: date | None,
        until: date | None,
        limit: int,
    ) -> list[tuple[Movement, str]]:
        """Movimientos con el nombre del producto, del más reciente al más antiguo."""
        ...

    async def stock(self, item_id: UUID) -> Decimal: ...
