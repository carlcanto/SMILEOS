"""Inventario de insumos. Las existencias no se guardan: se calculan sumando los
movimientos (inventario inicial, entradas, salidas y ajustes por conteo)."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

ZERO = Decimal("0")
EXPIRING_DAYS = 90  # "Próximo a vencer", como en el frontend [POR CONFIRMAR, D-47]


class ItemCategory(StrEnum):
    MATERIAL_ODONTOLOGICO = "material_odontologico"
    BIOSEGURIDAD = "bioseguridad"
    INSTRUMENTAL = "instrumental"
    MEDICAMENTOS = "medicamentos"
    LIMPIEZA = "limpieza"
    OFICINA = "oficina"
    OTRO = "otro"


class MovementKind(StrEnum):
    INICIAL = "inicial"  # existencia con la que se da de alta el producto
    ENTRADA = "entrada"  # compra o donación
    SALIDA = "salida"  # uso, merma o vencimiento
    AJUSTE = "ajuste"  # corrección por conteo físico (diferencia con signo)


class StockState(StrEnum):
    DISPONIBLE = "disponible"
    BAJO = "bajo"
    AGOTADO = "agotado"


class StockFilter(StrEnum):
    TODOS = "todos"
    DISPONIBLE = "disponible"
    BAJO = "bajo"  # bajo o agotado
    AGOTADO = "agotado"
    VENCIMIENTO = "vencimiento"  # vencido o próximo a vencer


ITEM_EDITABLE = frozenset(
    {
        "sku",
        "name",
        "category",
        "unit",
        "minimum",
        "unit_cost",
        "supplier",
        "lot",
        "expiration_date",
        "location",
        "notes",
    }
)


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    category: ItemCategory
    unit: str
    minimum: Decimal
    created_by: UUID
    created_at: datetime
    unit_cost: Decimal = ZERO
    supplier: str | None = None
    lot: str | None = None
    expiration_date: date | None = None
    location: str | None = None
    notes: str | None = None
    archived_at: datetime | None = None
    archived_by: UUID | None = None
    updated_at: datetime | None = None
    quantity: Decimal = ZERO  # calculada de los movimientos; no se guarda
    id: UUID = field(default_factory=uuid4)

    @property
    def archived(self) -> bool:
        return self.archived_at is not None

    @property
    def stock_state(self) -> StockState:
        if self.quantity <= 0:
            return StockState.AGOTADO
        if self.quantity <= self.minimum:
            return StockState.BAJO
        return StockState.DISPONIBLE

    def expired(self, today: date) -> bool:
        return self.expiration_date is not None and self.expiration_date < today

    def expiring_soon(self, today: date) -> bool:
        if self.expiration_date is None or self.expired(today):
            return False
        return self.expiration_date <= today + timedelta(days=EXPIRING_DAYS)

    @property
    def value(self) -> Decimal:
        return (max(self.quantity, ZERO) * self.unit_cost).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class Movement:
    item_id: UUID
    kind: MovementKind
    delta: Decimal  # positivo suma, negativo resta
    occurred_on: date
    created_by: UUID
    created_at: datetime
    reference: str | None = None
    notes: str | None = None
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class InventorySummary:
    active_items: int
    low_stock: int
    out_of_stock: int
    expired: int
    expiring_soon: int
    total_value: Decimal


def summarize(items: list[Item], today: date) -> InventorySummary:
    active = [i for i in items if not i.archived]
    return InventorySummary(
        active_items=len(active),
        low_stock=sum(1 for i in active if i.stock_state is StockState.BAJO),
        out_of_stock=sum(1 for i in active if i.stock_state is StockState.AGOTADO),
        expired=sum(1 for i in active if i.expired(today)),
        expiring_soon=sum(1 for i in active if i.expiring_soon(today)),
        total_value=sum((i.value for i in active), Decimal("0.00")),
    )


def matches_stock(item: Item, wanted: StockFilter, today: date) -> bool:
    if wanted is StockFilter.TODOS:
        return True
    if wanted is StockFilter.DISPONIBLE:
        return item.stock_state is StockState.DISPONIBLE
    if wanted is StockFilter.BAJO:
        return item.stock_state is not StockState.DISPONIBLE
    if wanted is StockFilter.AGOTADO:
        return item.stock_state is StockState.AGOTADO
    return item.expired(today) or item.expiring_soon(today)
