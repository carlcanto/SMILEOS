"""API de inventario de insumos (S8).

Permisos [POR CONFIRMAR, D-46]: el personal clínico (admin, odontólogo y recepción) ve el
inventario y registra entradas, salidas y ajustes; recepción y admin dan de alta y editan
productos; solo admin los retira. `soporte` no entra.
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request

from app.modules.identity.api.dependencies import (
    AdminUser,
    ClinicalStaff,
    ContextDep,
    SessionDep,
    require_roles,
)
from app.modules.identity.domain.entities import Role, User
from app.modules.inventory.api.schemas import (
    ItemIn,
    ItemOut,
    ItemPatch,
    MovementIn,
    MovementOut,
    MovementResultOut,
    SummaryOut,
)
from app.modules.inventory.composition import Inventory
from app.modules.inventory.domain.entities import ItemCategory, MovementKind, StockFilter
from app.shared.config import Settings

router = APIRouter(prefix="/api/v1/inventory", tags=["inventario"])

FrontDesk = Annotated[User, Depends(require_roles(Role.ADMIN, Role.RECEPCION))]


class Context:
    def __init__(self, inventory: Inventory, today: date) -> None:
        self.inventory = inventory
        self.today = today


def get_inventory(request: Request, session: SessionDep) -> Context:
    settings: Settings = request.app.state.settings
    today = datetime.now(ZoneInfo(settings.clinic_timezone)).date()
    return Context(Inventory(session, settings.clinic_timezone), today)


InventoryDep = Annotated[Context, Depends(get_inventory)]


@router.get("/items", summary="Listar artículos de inventario")
async def list_items(
    _: ClinicalStaff,
    inv: InventoryDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: ItemCategory | None = None,
    stock: StockFilter = StockFilter.TODOS,
    include_archived: bool = False,
) -> list[ItemOut]:
    """Productos con sus existencias. ``stock``: todos, disponible, bajo (bajo o agotado),
    agotado o vencimiento (vencido o por vencer en 90 días)."""
    items = await inv.inventory.find().execute(
        search=q, category=category, stock=stock, include_archived=include_archived
    )
    return [ItemOut.build(i, inv.today) for i in items]


@router.post("/items", summary="Crear un artículo de inventario", status_code=201)
async def create_item(user: FrontDesk, body: ItemIn, inv: InventoryDep, ctx: ContextDep) -> ItemOut:
    """Da de alta un producto. ``initial_quantity`` queda como movimiento inicial."""
    item = await inv.inventory.create().execute(user.id, body.to_input(), ctx)
    return ItemOut.build(item, inv.today)


@router.get("/items/{item_id}", summary="Consultar un artículo de inventario")
async def get_item(item_id: UUID, _: ClinicalStaff, inv: InventoryDep) -> ItemOut:
    return ItemOut.build(await inv.inventory.get().execute(item_id), inv.today)


@router.patch("/items/{item_id}", summary="Editar un artículo de inventario")
async def update_item(
    item_id: UUID, user: FrontDesk, body: ItemPatch, inv: InventoryDep, ctx: ContextDep
) -> ItemOut:
    """Edita los datos del producto. Las existencias solo cambian con movimientos."""
    item = await inv.inventory.update().execute(user.id, item_id, body.changes(), ctx)
    return ItemOut.build(item, inv.today)


@router.post("/items/{item_id}/archive", summary="Archivar un artículo de inventario")
async def archive_item(
    item_id: UUID, user: AdminUser, inv: InventoryDep, ctx: ContextDep
) -> ItemOut:
    """Retira el producto del inventario activo. Sus movimientos se conservan."""
    item = await inv.inventory.archive().execute(user.id, item_id, ctx)
    return ItemOut.build(item, inv.today)


@router.post(
    "/items/{item_id}/movements",
    summary="Registrar una entrada o salida de inventario",
    status_code=201,
)
async def record_movement(
    item_id: UUID, user: ClinicalStaff, body: MovementIn, inv: InventoryDep, ctx: ContextDep
) -> MovementResultOut:
    """Entrada o salida de ``quantity`` unidades, o ajuste a la existencia contada."""
    movement, item = await inv.inventory.move().execute(user.id, item_id, body.to_input(), ctx)
    return MovementResultOut(
        movement=MovementOut.build(movement, item.name), item=ItemOut.build(item, inv.today)
    )


@router.get("/movements", summary="Listar movimientos de inventario")
async def list_movements(
    _: ClinicalStaff,
    inv: InventoryDep,
    item_id: UUID | None = None,
    kind: MovementKind | None = None,
    since: Annotated[date | None, Query(alias="from")] = None,
    until: Annotated[date | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[MovementOut]:
    rows = await inv.inventory.movements().execute(
        item_id=item_id, kind=kind, since=since, until=until, limit=limit
    )
    return [MovementOut.build(m, name) for m, name in rows]


@router.get("/summary", summary="Consultar el resumen de inventario")
async def summary(_: ClinicalStaff, inv: InventoryDep) -> SummaryOut:
    """Indicadores: productos activos, con existencia baja o agotados, vencidos, por
    vencer y valor del inventario (existencia × costo unitario)."""
    return SummaryOut.build(await inv.inventory.summary().execute())
