from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.inventory.domain.entities import ItemCategory, MovementKind
from app.shared.db import Base

UNIQUE_ACTIVE_SKU = "uq_inventory_items_sku_active"
CATEGORY_SQL = "category IN ({})".format(", ".join(f"'{c.value}'" for c in ItemCategory))
KIND_SQL = "kind IN ({})".format(", ".join(f"'{k.value}'" for k in MovementKind))


class InventoryItemRecord(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (
        CheckConstraint(CATEGORY_SQL, name="category_valid"),
        CheckConstraint("minimum >= 0", name="minimum_not_negative"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
        CheckConstraint("(archived_at IS NULL) = (archived_by IS NULL)", name="archive_complete"),
        # El código es único entre los productos activos; uno retirado libera su código.
        Index(
            UNIQUE_ACTIVE_SKU,
            text("lower(sku)"),
            unique=True,
            postgresql_where=text("archived_at IS NULL"),
        ),
        Index("ix_inventory_items_category", "category"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(30))
    unit: Mapped[str] = mapped_column(String(30))
    minimum: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default=text("0"))
    supplier: Mapped[str | None] = mapped_column(String(120))
    lot: Mapped[str | None] = mapped_column(String(60))
    expiration_date: Mapped[date | None] = mapped_column(Date)
    location: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text, server_default=text("''"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class InventoryMovementRecord(Base):
    """Solo inserción: un disparador de la base impide editar o borrar movimientos."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(KIND_SQL, name="kind_valid"),
        CheckConstraint(
            "(kind IN ('inicial', 'entrada') AND delta > 0) "
            "OR (kind = 'salida' AND delta < 0) "
            "OR (kind = 'ajuste' AND delta <> 0)",
            name="delta_sign",
        ),
        Index("ix_inventory_movements_item_created", "item_id", "created_at"),
        Index("ix_inventory_movements_occurred", "occurred_on"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    item_id: Mapped[UUID] = mapped_column(ForeignKey("inventory_items.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(10))
    delta: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    occurred_on: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
