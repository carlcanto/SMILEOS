from dataclasses import fields
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inventory.domain.entities import (
    ZERO,
    Item,
    ItemCategory,
    Movement,
    MovementKind,
)
from app.modules.inventory.infrastructure.orm import (
    UNIQUE_ACTIVE_SKU,
    InventoryItemRecord,
    InventoryMovementRecord,
)
from app.modules.patients.domain.entities import normalize_search_text
from app.shared.domain import DomainError

_ITEM_FIELDS = [f.name for f in fields(Item) if f.name not in {"category", "quantity"}]
_MOVEMENT_FIELDS = [f.name for f in fields(Movement) if f.name != "kind"]


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _stock() -> Any:
    return (
        select(func.coalesce(func.sum(InventoryMovementRecord.delta), 0))
        .where(InventoryMovementRecord.item_id == InventoryItemRecord.id)
        .correlate(InventoryItemRecord)
        .scalar_subquery()
    )


def _item(record: InventoryItemRecord, quantity: Decimal) -> Item:
    values: dict[str, Any] = {name: getattr(record, name) for name in _ITEM_FIELDS}
    return Item(category=ItemCategory(record.category), quantity=Decimal(quantity), **values)


def _movement(record: InventoryMovementRecord) -> Movement:
    values: dict[str, Any] = {name: getattr(record, name) for name in _MOVEMENT_FIELDS}
    return Movement(kind=MovementKind(record.kind), **values)


def _apply(record: InventoryItemRecord, item: Item) -> None:
    for name in _ITEM_FIELDS:
        setattr(record, name, getattr(item, name))
    record.category = item.category.value
    record.search_text = normalize_search_text(item.sku, item.name, item.supplier, item.lot)


class SqlInventoryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as error:
            await self._session.rollback()
            if UNIQUE_ACTIVE_SKU in str(error.orig):
                raise DomainError(
                    "sku_taken", "Ya existe un producto activo con ese código."
                ) from error
            raise

    async def add_item(self, item: Item) -> None:
        record = InventoryItemRecord()
        _apply(record, item)
        self._session.add(record)
        await self._flush()

    async def save_item(self, item: Item) -> None:
        record = await self._session.get(InventoryItemRecord, item.id)
        assert record is not None
        _apply(record, item)
        await self._flush()

    async def get_item(self, item_id: UUID, *, lock: bool = False) -> Item | None:
        if lock:
            record = await self._session.scalar(
                select(InventoryItemRecord)
                .where(InventoryItemRecord.id == item_id)
                .with_for_update()
            )
            if record is None:
                return None
            return _item(record, await self.stock(item_id))
        row = (
            await self._session.execute(
                select(InventoryItemRecord, _stock()).where(InventoryItemRecord.id == item_id)
            )
        ).one_or_none()
        return _item(row[0], row[1]) if row else None

    async def find_items(
        self,
        *,
        search: str | None,
        category: ItemCategory | None,
        include_archived: bool,
    ) -> list[Item]:
        statement: Select[Any] = select(InventoryItemRecord, _stock())
        if not include_archived:
            statement = statement.where(InventoryItemRecord.archived_at.is_(None))
        if category is not None:
            statement = statement.where(InventoryItemRecord.category == category.value)
        for term in normalize_search_text(search).split():
            statement = statement.where(
                InventoryItemRecord.search_text.like(f"%{_escape_like(term)}%", escape="\\")
            )
        statement = statement.order_by(InventoryItemRecord.name, InventoryItemRecord.sku)
        rows = (await self._session.execute(statement)).all()
        return [_item(record, quantity) for record, quantity in rows]

    async def add_movement(self, movement: Movement) -> None:
        values = {name: getattr(movement, name) for name in _MOVEMENT_FIELDS}
        self._session.add(InventoryMovementRecord(kind=movement.kind.value, **values))
        await self._session.flush()

    async def find_movements(
        self,
        *,
        item_id: UUID | None,
        kind: MovementKind | None,
        since: date | None,
        until: date | None,
        limit: int,
    ) -> list[tuple[Movement, str]]:
        m = InventoryMovementRecord
        statement = select(m, InventoryItemRecord.name).join(
            InventoryItemRecord, InventoryItemRecord.id == m.item_id
        )
        if item_id is not None:
            statement = statement.where(m.item_id == item_id)
        if kind is not None:
            statement = statement.where(m.kind == kind.value)
        if since is not None:
            statement = statement.where(m.occurred_on >= since)
        if until is not None:
            statement = statement.where(m.occurred_on <= until)
        statement = statement.order_by(
            m.occurred_on.desc(), m.created_at.desc(), m.id.desc()
        ).limit(limit)
        rows = (await self._session.execute(statement)).all()
        return [(_movement(record), name) for record, name in rows]

    async def stock(self, item_id: UUID) -> Decimal:
        total = await self._session.scalar(
            select(func.coalesce(func.sum(InventoryMovementRecord.delta), ZERO)).where(
                InventoryMovementRecord.item_id == item_id
            )
        )
        return Decimal(total or 0)
