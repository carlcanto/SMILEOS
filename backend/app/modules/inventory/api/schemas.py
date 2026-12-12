from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.modules.inventory.application.use_cases import MovementInput, NewItem
from app.modules.inventory.domain.entities import (
    InventorySummary,
    Item,
    ItemCategory,
    Movement,
    MovementKind,
)
from app.shared.domain import DomainError
from app.shared.schemas import OptText60, OptText120, OptText500, OptText2000

Sku = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=40, pattern=r"^\S+$"),
]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Quantity = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Cost = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class ItemIn(BaseModel):
    sku: Sku
    name: Text120
    category: ItemCategory
    unit: Unit = "unidad"
    minimum: Quantity = Decimal("0")
    unit_cost: Cost = Decimal("0")
    supplier: OptText120 = None
    lot: OptText60 = None
    expiration_date: date | None = None
    location: OptText120 = None
    notes: OptText2000 = None
    initial_quantity: Quantity = Decimal("0")

    def to_input(self) -> NewItem:
        return NewItem(**self.model_dump())


class ItemPatch(BaseModel):
    sku: Sku | None = None
    name: Text120 | None = None
    category: ItemCategory | None = None
    unit: Unit | None = None
    minimum: Quantity | None = None
    unit_cost: Cost | None = None
    supplier: OptText120 = None
    lot: OptText60 = None
    expiration_date: date | None = None
    location: OptText120 = None
    notes: OptText2000 = None

    def changes(self) -> dict[str, Any]:
        values = self.model_dump(exclude_unset=True)
        for name in ("sku", "name", "category", "unit", "minimum", "unit_cost"):
            if name in values and values[name] is None:
                raise DomainError("required_field", f"El campo {name} no puede quedar vacío.")
        return values


class ItemOut(BaseModel):
    id: UUID
    sku: str
    name: str
    category: ItemCategory
    unit: str
    quantity: Decimal
    minimum: Decimal
    stock_state: str
    unit_cost: Decimal
    value: Decimal
    supplier: str | None
    lot: str | None
    expiration_date: date | None
    expired: bool
    expiring_soon: bool
    location: str | None
    notes: str | None
    archived: bool
    created_at: datetime
    updated_at: datetime | None

    @classmethod
    def build(cls, item: Item, today: date) -> "ItemOut":
        return cls(
            id=item.id,
            sku=item.sku,
            name=item.name,
            category=item.category,
            unit=item.unit,
            quantity=item.quantity,
            minimum=item.minimum,
            stock_state=item.stock_state.value,
            unit_cost=item.unit_cost,
            value=item.value,
            supplier=item.supplier,
            lot=item.lot,
            expiration_date=item.expiration_date,
            expired=item.expired(today),
            expiring_soon=item.expiring_soon(today),
            location=item.location,
            notes=item.notes,
            archived=item.archived,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )


class MovementIn(BaseModel):
    kind: MovementKind = Field(
        description="entrada o salida (cantidad > 0), o ajuste (existencia contada)"
    )
    quantity: Quantity
    occurred_on: date | None = None
    reference: OptText120 = None
    notes: OptText500 = None

    def to_input(self) -> MovementInput:
        return MovementInput(**self.model_dump())


class MovementOut(BaseModel):
    id: UUID
    item_id: UUID
    item_name: str
    kind: MovementKind
    quantity: Decimal
    delta: Decimal
    occurred_on: date
    reference: str | None
    notes: str | None
    created_by: UUID
    created_at: datetime

    @classmethod
    def build(cls, movement: Movement, item_name: str) -> "MovementOut":
        return cls(
            id=movement.id,
            item_id=movement.item_id,
            item_name=item_name,
            kind=movement.kind,
            quantity=abs(movement.delta),
            delta=movement.delta,
            occurred_on=movement.occurred_on,
            reference=movement.reference,
            notes=movement.notes,
            created_by=movement.created_by,
            created_at=movement.created_at,
        )


class MovementResultOut(BaseModel):
    movement: MovementOut
    item: ItemOut


class SummaryOut(BaseModel):
    active_items: int
    low_stock: int
    out_of_stock: int
    expired: int
    expiring_soon: int
    total_value: Decimal

    @classmethod
    def build(cls, summary: InventorySummary) -> "SummaryOut":
        return cls(**vars(summary))
