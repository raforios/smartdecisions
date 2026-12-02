'''
    Receipts as the warehouse lists them: each line with its product and
    where each part of it went, or what it waits for. VENDER reads only the
    status, never this.
'''
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session

from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest
from models.wms_outbound import OutboundOrder
from schemas.wms_inbound import InboundLineView, InboundListResponse, InboundSummary, PlacedPart
from services.wms_inbound import placed_of, units_of
from services.wms_members import scoped_warehouses
from services.wms_stock import spots_of


def location_codes(
    db: Session,
    client: str,
    warehouses: list[Warehouse]
) -> dict[int, tuple[str, str]]:
    '''
        The label and code of every location of the warehouses.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouses (list[Warehouse]): The warehouses.

        Returns:
            dict[int, tuple[str, str]]: Per location id, its label and code.
    '''
    unique = {one.id: one for one in warehouses if one is not None}
    return {spot.level.id: (spot.level.label_id, spot.code)
            for spot in spots_of(db, client, list(unique.values()))}


def in_scope(
    model: type[InboundRequest] | type[OutboundOrder],
    scope: list[int]
) -> ColumnElement[bool]:
    '''
        The documents of some warehouses: those that ran there, and those
        still waiting for VENDER's warehouse matched to one of them.

        Args:
            model (type): InboundRequest or OutboundOrder.
            scope (list[int]): The warehouses.
    '''
    matched = select(Warehouse.vender_warehouse_id).where(Warehouse.id.in_(scope))
    return or_(model.warehouse_id.in_(scope),
               and_(model.warehouse_id.is_(None), model.vender_warehouse_id.in_(matched)))


def _line_view(
    line: InboundLine,
    codes: dict[int, tuple[str, str]]
) -> InboundLineView:
    '''
        A line with its product and its placements, in units: per location,
        what went in less what a resend took back, in the order it went in.

        Args:
            line (InboundLine): The line.
            codes (dict[int, tuple[str, str]]): Per location id, its label and code.
    '''
    placed: dict[int, float] = {}
    for one in line.placements:
        level_id = one.to_level_id or one.from_level_id
        sign = 1 if one.to_level_id else -1
        placed[level_id] = round(placed.get(level_id, 0.0) + sign * float(one.quantity), 3)
    return InboundLineView(
        line_number = line.line_number, sku = line.product.sku,
        name = line.product.name,
        lot = line.lot.lot_code if line.lot else None, units = float(line.units),
        packages = float(line.packages), quantity = units_of(line),
        quantity_done = placed_of(line),
        placements = [PlacedPart(code = codes.get(level_id, ('', ''))[1],
                                 label_id = codes.get(level_id, ('', ''))[0], quantity = quantity)
                      for level_id, quantity in placed.items() if quantity > 0])


def list_inbound(
    db: Session,
    client: str,
    warehouse_id: int | None
) -> InboundListResponse:
    '''
        The client's receipts, of a warehouse when given, the latest first,
        each line with where it went.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int | None): Only this warehouse's; for someone
                working in a facility, always one of its own.

        Returns:
            InboundListResponse: Each receipt with its detail.
    '''
    query = select(InboundRequest).where(InboundRequest.client == client)
    scope = scoped_warehouses(db, warehouse_id)
    if scope is not None:
        query = query.where(in_scope(InboundRequest, scope))
    rows = db.scalars(query.order_by(InboundRequest.id.desc())).all()
    codes = location_codes(db, client, [row.warehouse for row in rows])
    return InboundListResponse(items = [InboundSummary(
        request_id = str(row.id), warehouse_id = row.warehouse_id,
        warehouse_code = row.warehouse.code if row.warehouse else None,
        vender_warehouse_code = row.vender_warehouse.code,
        vender_warehouse_name = row.vender_warehouse.description,
        supplier_name = row.supplier.name,
        vender_id = row.vender_id, document_date = row.document_date,
        description = row.description, status = row.status, initial_load = row.initial_load,
        received_at = row.received_at, lines = [_line_view(line, codes) for line in row.lines]
    ) for row in rows])
