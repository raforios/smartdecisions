'''
    Receipts as the warehouse lists them to place: each line with its product
    and where each part of it went. VENDER reads only the status, never this.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from models.wms_inbound import InboundLine, InboundRequest
from schemas.wms_inbound import InboundLineView, InboundListResponse, InboundSummary, PlacedPart
from services.wms_members import NOWHERE, scoped_city
from services.wms_inbound import placed_of, same_city
from services.wms_stock import city_warehouses, spots_of


def _line_view(
    line: InboundLine,
    codes: dict[int, tuple[str, str]]
) -> InboundLineView:
    '''
        A line with its product and its placements, in its presentation.

        Args:
            line (InboundLine): The line.
            codes (dict[int, tuple[str, str]]): Per location id, its label and code.
    '''
    factor = float(line.unit.factor)
    return InboundLineView(
        line_number = line.line_number, sku = line.product.sku,
        description = line.product.description, lot = line.lot.lot_code if line.lot else None,
        unit = line.unit.unit, quantity = float(line.quantity), quantity_done = placed_of(line),
        placements = [PlacedPart(code = codes.get(one.to_level_id, ('', ''))[1],
                                 label_id = codes.get(one.to_level_id, ('', ''))[0],
                                 quantity = round(float(one.quantity) / factor, 3))
                      for one in line.placements])


def list_inbound(
    db: Session,
    client: str,
    city: str | None
) -> InboundListResponse:
    '''
        The client's receipts, of a city when given, the latest first, each
        line with where it went.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            city (str | None): Only this city's; for someone working in a facility, always its own.

        Returns:
            InboundListResponse: Each receipt with its detail.
    '''
    city = scoped_city(db, city)
    if city == NOWHERE:
        return InboundListResponse(items = [])
    query = select(InboundRequest).where(InboundRequest.client == client)
    if city:
        query = query.where(same_city(InboundRequest.city, city))
    rows = db.scalars(query.order_by(InboundRequest.id.desc())).all()
    codes = {}
    for town in {row.city for row in rows}:
        codes.update({spot.level.id: (spot.level.label_id, spot.code)
                      for spot in spots_of(db, client, city_warehouses(db, client, town))})
    return InboundListResponse(items = [InboundSummary(
        request_id = str(row.id), kind = row.kind, city = row.city, reference = row.reference,
        document_date = row.document_date, supplier_name = row.supplier_name, status = row.status,
        received_at = row.received_at, lines = [_line_view(line, codes) for line in row.lines]
    ) for row in rows])
