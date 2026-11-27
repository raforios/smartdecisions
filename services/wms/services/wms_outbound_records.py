'''
    Dispatch orders as the warehouse lists them: the guide, each line with
    the locations it is taken from, their lot and expiry, and what it still
    waits for or fell short.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from models.wms_outbound import OutboundLine, OutboundOrder
from schemas.wms_outbound import OutboundLineView, OutboundListResponse, OutboundSummary
from schemas.wms_outbound import PickLocation
from services.wms_inbound_records import in_scope, location_codes
from services.wms_members import scoped_warehouses
from services.wms_outbound import has_break, line_figures


def _line_view(
    line: OutboundLine,
    codes: dict[int, tuple[str, str]]
) -> OutboundLineView:
    '''
        A line with the locations it is taken from, in units, and what is
        taken from the initial load still to place, with no location.

        Args:
            line (OutboundLine): The line.
            codes (dict[int, tuple[str, str]]): Per location id, its label and code.
    '''
    asked, picked, short = line_figures(line)
    return OutboundLineView(
        line_number = line.line_number, sku = line.product.sku, name = line.product.name,
        lot = line.lot_code,
        units = float(line.units), packages = float(line.packages), quantity = asked,
        picked = picked, shortage = short,
        locations = [PickLocation(
            label_id = codes.get(one.level_id, ('', ''))[0],
            code = codes.get(one.level_id, ('', ''))[1],
            lot = one.lot.lot_code if one.lot else None,
            expiry_date = one.lot.expiry_date if one.lot else None,
            quantity = round(float(one.quantity), 3), to_place = one.level_id is None
        ) for one in line.reservations])


def list_outbound(
    db: Session,
    client: str,
    warehouse_id: int | None
) -> OutboundListResponse:
    '''
        The client's orders, of a warehouse when given, the latest first,
        each line with where it is taken from.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int | None): Only this warehouse's; for someone
                working in a facility, always one of its own.

        Returns:
            OutboundListResponse: Each order with its lines and locations.
    '''
    query = select(OutboundOrder).where(OutboundOrder.client == client)
    scope = scoped_warehouses(db, warehouse_id)
    if scope is not None:
        query = query.where(in_scope(OutboundOrder, scope))
    orders = db.scalars(query.order_by(OutboundOrder.id.desc())).all()
    codes = location_codes(db, client, [order.warehouse for order in orders])
    return OutboundListResponse(items = [OutboundSummary(
        order_id = str(order.id), warehouse_id = order.warehouse_id,
        warehouse_code = order.warehouse.code if order.warehouse else None,
        vender_warehouse_code = order.vender_warehouse.code,
        vender_warehouse_name = order.vender_warehouse.description,
        supplier_name = order.supplier.name,
        vender_id = order.vender_id, document_date = order.document_date,
        description = order.description,
        status = order.status, inventory_break = has_break(order),
        received_at = order.received_at,
        lines = [_line_view(line, codes) for line in order.lines]
    ) for order in orders])
