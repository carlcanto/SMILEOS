"""Casos de uso del inventario. Cada escritura queda en la bitácora con ids, tipo y nombres
de campos; las cantidades y costos no son datos clínicos pero tampoco hacen falta ahí."""

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from app.modules.audit.application.ports import AuditRecorder
from app.modules.audit.domain.events import AuditEvent
from app.modules.inventory.application.ports import InventoryRepository
from app.modules.inventory.domain.entities import (
    ITEM_EDITABLE,
    ZERO,
    InventorySummary,
    Item,
    ItemCategory,
    Movement,
    MovementKind,
    StockFilter,
    matches_stock,
    summarize,
)
from app.shared.domain import DomainError, RequestContext
from app.shared.ports import Clock, UnitOfWork

ENTITY = "inventory_item"
CENT = Decimal("0.01")


@dataclass(frozen=True)
class InventoryDeps:
    repo: InventoryRepository
    audit: AuditRecorder
    uow: UnitOfWork
    clock: Clock
    timezone: str

    def today(self) -> date:
        return self.clock.now().astimezone(ZoneInfo(self.timezone)).date()


def item_not_found() -> DomainError:
    return DomainError("inventory_item_not_found", "No existe un producto con ese identificador.")


async def _audit(
    deps: InventoryDeps,
    action: str,
    actor: UUID,
    item_id: UUID,
    ctx: RequestContext,
    details: dict[str, object],
) -> None:
    await deps.audit.record(
        AuditEvent(
            action=action,
            actor_user_id=actor,
            entity_type=ENTITY,
            entity_id=str(item_id),
            details=details,
            ip=ctx.ip,
            request_id=ctx.request_id,
        )
    )


@dataclass(frozen=True)
class NewItem:
    sku: str
    name: str
    category: ItemCategory
    unit: str
    minimum: Decimal
    unit_cost: Decimal = ZERO
    supplier: str | None = None
    lot: str | None = None
    expiration_date: date | None = None
    location: str | None = None
    notes: str | None = None
    initial_quantity: Decimal = ZERO


class CreateItem:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(self, actor: UUID, data: NewItem, ctx: RequestContext) -> Item:
        now = self._d.clock.now()
        values = {name: getattr(data, name) for name in ITEM_EDITABLE}
        item = Item(created_by=actor, created_at=now, updated_at=now, **values)
        await self._d.repo.add_item(item)
        if data.initial_quantity > 0:
            await self._d.repo.add_movement(
                Movement(
                    item_id=item.id,
                    kind=MovementKind.INICIAL,
                    delta=data.initial_quantity,
                    occurred_on=self._d.today(),
                    created_by=actor,
                    created_at=now,
                    notes="Existencia inicial del producto",
                )
            )
        await _audit(self._d, "inventory_item_created", actor, item.id, ctx, {})
        await self._d.uow.commit()
        return replace(item, quantity=data.initial_quantity.quantize(CENT))


class GetItem:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(self, item_id: UUID) -> Item:
        item = await self._d.repo.get_item(item_id)
        if item is None:
            raise item_not_found()
        return item


class ListItems:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(
        self,
        *,
        search: str | None = None,
        category: ItemCategory | None = None,
        stock: StockFilter = StockFilter.TODOS,
        include_archived: bool = False,
    ) -> list[Item]:
        items = await self._d.repo.find_items(
            search=search, category=category, include_archived=include_archived
        )
        today = self._d.today()
        return [i for i in items if matches_stock(i, stock, today)]


class UpdateItem:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(
        self, actor: UUID, item_id: UUID, changes: dict[str, Any], ctx: RequestContext
    ) -> Item:
        unknown = set(changes) - ITEM_EDITABLE
        if unknown:  # pragma: no cover - la API solo envía campos editables
            raise DomainError("validation_error", "Hay campos que no se pueden editar.")
        item = await self._d.repo.get_item(item_id)
        if item is None:
            raise item_not_found()
        if item.archived:
            raise DomainError("inventory_item_archived", "El producto está retirado.")
        changed = {k: v for k, v in changes.items() if getattr(item, k) != v}
        if not changed:
            return item
        updated = replace(item, updated_at=self._d.clock.now(), **changed)
        await self._d.repo.save_item(updated)
        await _audit(
            self._d, "inventory_item_updated", actor, item.id, ctx, {"fields": sorted(changed)}
        )
        await self._d.uow.commit()
        return updated


class ArchiveItem:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(self, actor: UUID, item_id: UUID, ctx: RequestContext) -> Item:
        item = await self._d.repo.get_item(item_id)
        if item is None:
            raise item_not_found()
        if item.archived:
            raise DomainError("inventory_item_archived", "El producto ya está retirado.")
        now = self._d.clock.now()
        archived = replace(item, archived_at=now, archived_by=actor, updated_at=now)
        await self._d.repo.save_item(archived)
        await _audit(self._d, "inventory_item_archived", actor, item.id, ctx, {})
        await self._d.uow.commit()
        return archived


@dataclass(frozen=True)
class MovementInput:
    kind: MovementKind
    quantity: Decimal  # entrada y salida: cantidad > 0; ajuste: existencia contada >= 0
    occurred_on: date | None = None
    reference: str | None = None
    notes: str | None = None


class RecordMovement:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(
        self, actor: UUID, item_id: UUID, data: MovementInput, ctx: RequestContext
    ) -> tuple[Movement, Item]:
        if data.kind is MovementKind.INICIAL:
            raise DomainError(
                "invalid_movement", "La existencia inicial se registra al crear el producto."
            )
        today = self._d.today()
        occurred_on = data.occurred_on or today
        if occurred_on > today:
            raise DomainError("invalid_movement", "El movimiento no puede tener fecha futura.")
        item = await self._d.repo.get_item(item_id, lock=True)
        if item is None:
            raise item_not_found()
        if item.archived:
            raise DomainError("inventory_item_archived", "El producto está retirado.")
        if data.kind is MovementKind.AJUSTE:
            if data.quantity < 0:
                raise DomainError(
                    "invalid_movement", "La existencia contada no puede ser negativa."
                )
            delta = data.quantity - item.quantity
            if delta == 0:
                raise DomainError("invalid_movement", "La existencia contada ya coincide.")
        else:
            if data.quantity <= 0:
                raise DomainError("invalid_movement", "La cantidad debe ser mayor que cero.")
            delta = data.quantity if data.kind is MovementKind.ENTRADA else -data.quantity
            if item.quantity + delta < 0:
                raise DomainError(
                    "insufficient_stock", "La salida supera las existencias disponibles."
                )
        delta = delta.quantize(CENT)
        movement = Movement(
            item_id=item.id,
            kind=data.kind,
            delta=delta,
            occurred_on=occurred_on,
            created_by=actor,
            created_at=self._d.clock.now(),
            reference=data.reference,
            notes=data.notes,
        )
        await self._d.repo.add_movement(movement)
        await _audit(
            self._d,
            "inventory_movement_recorded",
            actor,
            item.id,
            ctx,
            {"kind": data.kind.value, "movement_id": str(movement.id)},
        )
        await self._d.uow.commit()
        return movement, replace(item, quantity=(item.quantity + delta).quantize(CENT))


class ListMovements:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(
        self,
        *,
        item_id: UUID | None = None,
        kind: MovementKind | None = None,
        since: date | None = None,
        until: date | None = None,
        limit: int = 100,
    ) -> list[tuple[Movement, str]]:
        if since is not None and until is not None and until < since:
            raise DomainError(
                "invalid_period", "La fecha final no puede ser anterior a la inicial."
            )
        if item_id is not None and await self._d.repo.get_item(item_id) is None:
            raise item_not_found()
        return await self._d.repo.find_movements(
            item_id=item_id, kind=kind, since=since, until=until, limit=limit
        )


class GetSummary:
    def __init__(self, deps: InventoryDeps) -> None:
        self._d = deps

    async def execute(self) -> InventorySummary:
        items = await self._d.repo.find_items(search=None, category=None, include_archived=False)
        return summarize(items, self._d.today())
