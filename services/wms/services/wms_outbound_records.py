'''
    Dispatch orders as the warehouse lists them to pick: each line with the
    locations set aside for it, their lot and expiry, and what fell short.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from models.wms_outbound import OutboundOrder
from schemas.wms_outbound import OutboundLineView, OutboundListResponse, OutboundSummary
from schemas.wms_outbound import PickLocation
from services.wms_members import NOWHERE, scoped_city
from services.wms_inbound import same_city
from services.wms_outbound import factor_of, has_break, line_figures
from services.wms_stock import city_warehouses, spots_of


def list_outbound(
    db: Session,
    client: str,
    city: str | None
) -> OutboundListResponse:
    '''
        The client's orders, of a city when given, the latest first, each
        line with where to pick it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            city (str | None): Only this city's; for someone working in a facility, always its own.

        Returns:
            OutboundListResponse: Each order with its lines and locations.
    '''
    city = scoped_city(db, city)
    if city == NOWHERE:
        return OutboundListResponse(items = [])
    query = select(OutboundOrder).where(OutboundOrder.client == client)
    if city:
        query = query.where(same_city(OutboundOrder.city, city))
    orders = db.scalars(query.order_by(OutboundOrder.id.desc())).all()
    codes = {}
    for town in {order.city for order in orders}:
        codes.update({spot.level.id: (spot.level.label_id, spot.code)
                      for spot in spots_of(db, client, city_warehouses(db, client, town))})
    items = []
    for order in orders:
        lines = []
        for line in order.lines:
            asked, picked, short = line_figures(line)
            factor = factor_of(line)
            lines.append(OutboundLineView(
                line_number = line.line_number, sku = line.sku,
                description = line.product.description if line.product else None,
                unit = line.unit_name, quantity = asked, lot = line.lot_code, picked = picked,
                shortage = short,
                locations = [PickLocation(
                    label_id = codes.get(one.level_id, ('', ''))[0],
                    code = codes.get(one.level_id, ('', ''))[1],
                    lot = one.lot.lot_code if one.lot else None,
                    expiry_date = one.lot.expiry_date if one.lot else None,
                    quantity = round(float(one.quantity) / factor, 3),
                    picked = round(sum(float(pick.quantity) for pick in one.picks) / factor, 3)
                ) for one in line.reservations]))
        items.append(OutboundSummary(
            order_id = str(order.id), order_number = order.order_number, city = order.city,
            customer_name = order.customer_name, route_code = order.route_code,
            truck_code = order.truck_code, delivery_date = order.delivery_date,
            status = order.status, inventory_break = has_break(order),
            received_at = order.received_at, lines = lines))
    return OutboundListResponse(items = items)
