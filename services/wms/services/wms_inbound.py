'''
    Receipts from VENDER and the client's products.

    A receipt is accepted at once (202) and waits in the facilities of its
    city until the warehouse places it. Each line names a product of the
    catalog by its SKU; a line that cannot enter (a product out of the
    catalog, a presentation it lacks, a lot or expiry it requires) is set
    aside with its reason and the rest enters (Rafael, 16-nov-2026). A
    resend under the same idempotency key answers the same and records
    nothing; another message under that key is refused. VENDER only learns
    whether a receipt was processed, never where it went.
'''
import hashlib

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Facility
from models.wms_inbound import InboundLine, InboundRequest, Lot, Product
from models.wms_outbound import OutboundOrder
from schemas.wms_inbound import (
    InboundAccepted,
    InboundError,
    InboundIn,
    InboundLineIn,
    InboundLineStatus,
    InboundStatus,
    InboundStatusOut,
    LineRejected,
    PresentationOut,
    ProductOut,
    ProductsResponse
)
from schemas.wms_outbound import OutboundIn


def same_city(
    column: InstrumentedAttribute,
    city: str
) -> ColumnElement[bool]:
    '''
        A city compared the way VENDER and the facilities may write it:
        trimmed and without case.

        Args:
            column (InstrumentedAttribute): The column holding a city.
            city (str): The city asked for.
    '''
    return func.lower(func.trim(column)) == city.strip().lower()


def _line_reason(
    db: Session,
    product: Product | None,
    line: InboundLineIn
) -> InboundError | None:
    '''
        Why a line cannot enter, if it cannot: its product is not in the
        catalog (or was withdrawn), its presentation is not one of the
        product's, or it lacks the lot or the expiry its product tracks. A
        lot already recorded with its expiry needs no expiry again.

        Args:
            db (Session): The database session.
            product (Product | None): The line's product, when recorded.
            line (InboundLineIn): The line received.
    '''
    if product is None or not product.active:
        return InboundError.PRODUCT_NOT_IN_CATALOG
    if line.unit not in {unit.unit for unit in product.units}:
        return InboundError.UNKNOWN_UNIT
    if product.tracks_lot and not line.lot:
        return InboundError.LOT_REQUIRED
    if product.tracks_expiry and line.expiry_date is None:
        known = db.scalar(select(Lot.expiry_date).where(
            Lot.product_id == product.id, Lot.lot_code == line.lot)) if line.lot else None
        if known is None:
            return InboundError.EXPIRY_REQUIRED
    return None


def _lot(
    db: Session,
    product: Product,
    line: InboundLineIn
) -> Lot | None:
    '''
        The line's lot, created the first time; its dates come from the
        message when it gives them.

        Args:
            db (Session): The database session.
            product (Product): The product.
            line (InboundLineIn): The line received.
    '''
    if not line.lot:
        return None
    lot = db.scalar(select(Lot).where(Lot.product_id == product.id, Lot.lot_code == line.lot))
    if lot is None:
        lot = Lot(product_id = product.id, lot_code = line.lot)
        db.add(lot)
    lot.production_date = line.production_date or lot.production_date
    lot.expiry_date = line.expiry_date or lot.expiry_date
    db.flush()
    return lot


def _accepted(
    request: InboundRequest,
    rejected: list[LineRejected]
) -> InboundAccepted:
    '''
        The immediate answer for a receipt.

        Args:
            request (InboundRequest): The receipt.
            rejected (list[LineRejected]): The lines set aside.
    '''
    return InboundAccepted(request_id = str(request.id), status = request.status,
                           lines_received = len(request.lines), lines_rejected = rejected)


def _sort_lines(
    db: Session,
    client: str,
    data: InboundIn
) -> tuple[list[tuple[int, InboundLineIn, Product]], list[LineRejected]]:
    '''
        The lines of a receipt that enter, each with its number and product,
        and those set aside with their reason.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt.
    '''
    products = {row.sku: row for row in db.scalars(select(Product).where(
        Product.client == client, Product.sku.in_({line.sku for line in data.lines})))}
    entering, rejected = [], []
    for number, line in enumerate(data.lines, start = 1):
        product = products.get(line.sku)
        reason = _line_reason(db, product, line)
        if reason is None:
            entering.append((number, line, product))
        else:
            rejected.append(LineRejected(line_number = number, sku = line.sku, reason = reason))
    return entering, rejected


def still_rejected(
    sent: InboundRequest | OutboundOrder,
    rejected: list[LineRejected]
) -> list[LineRejected]:
    '''
        A resend answers as the first time: the lines of the message that did
        not enter are set aside again.

        Args:
            sent (InboundRequest | OutboundOrder): What was recorded.
            rejected (list[LineRejected]): What the message sets aside now.
    '''
    entered = {line.line_number for line in sent.lines}
    return [one for one in rejected if one.line_number not in entered]


def check_request(
    db: Session,
    target: tuple[str, type[InboundRequest] | type[OutboundOrder]],
    data: InboundIn | OutboundIn,
    idempotency_key: str | None
) -> tuple[str, InboundRequest | OutboundOrder | None]:
    '''
        The hash of a message from VENDER and what was already recorded
        under its key: a receipt or an order.

        Args:
            db (Session): The database session.
            target (tuple): The company the token names and the kind of
                message (InboundRequest or OutboundOrder).
            data (InboundIn | OutboundIn): The message.
            idempotency_key (str | None): The `Idempotency-Key` header.

        Raises:
            InvalidInputError: IDEMPOTENCY_KEY_REQUIRED.
            RegisterAlreadyExistsError: DUPLICATE_REQUEST.
            RegisterNotFoundError: CITY_NOT_FOUND.
    '''
    client, model = target
    if not idempotency_key or not idempotency_key.strip():
        raise InvalidInputError(detail = InboundError.IDEMPOTENCY_KEY_REQUIRED.value)
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    sent = db.scalar(select(model).where(model.client == client,
                                         model.idempotency_key == idempotency_key))
    if sent is not None and sent.request_hash != digest:
        raise RegisterAlreadyExistsError(detail = InboundError.DUPLICATE_REQUEST.value)
    if sent is None and db.scalar(select(Facility.id).where(
            Facility.client == client, same_city(Facility.city, data.city))) is None:
        raise RegisterNotFoundError(detail = InboundError.CITY_NOT_FOUND.value)
    return digest, sent


def receive_inbound(
    db: Session,
    client: str,
    data: InboundIn,
    idempotency_key: str | None,
    user: str
) -> InboundAccepted:
    '''
        Accepts a receipt from VENDER.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt.
            idempotency_key (str | None): The `Idempotency-Key` header.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: The receipt's id, its status, its lines and those
                set aside; REJECTED with no id when none entered.

        Raises:
            InvalidInputError: IDEMPOTENCY_KEY_REQUIRED.
            RegisterAlreadyExistsError: DUPLICATE_REQUEST.
            RegisterNotFoundError: CITY_NOT_FOUND.
    '''
    digest, sent = check_request(db, (client, InboundRequest), data, idempotency_key)
    entering, rejected = _sort_lines(db, client, data)
    if sent is not None:
        return _accepted(sent, still_rejected(sent, rejected))
    if not entering:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = rejected)
    request = InboundRequest(
        client = client, city = data.city.strip(), kind = data.kind, reference = data.reference,
        document_date = data.document_date, idempotency_key = idempotency_key,
        supplier_code = data.supplier.code if data.supplier else None,
        supplier_name = data.supplier.name if data.supplier else None,
        request_hash = digest, received_by = user)
    for number, line, product in entering:
        request.lines.append(InboundLine(
            line_number = number, product_id = product.id,
            unit_id = next(one.id for one in product.units if one.unit == line.unit),
            lot = _lot(db, product, line), quantity = line.quantity))
    db.add(request)
    db.flush()
    message = (f'{user} sent receipt {data.reference} ({request.id}) for {client} in '
               f'{data.city}; {len(rejected)} line(s) set aside.')
    logger.info(message)
    return _accepted(request, rejected)


def placed_of(line: InboundLine) -> float:
    '''
        How much of a line was placed, in its presentation: its placements
        are in base units.

        Args:
            line (InboundLine): The line.
    '''
    return round(sum(float(one.quantity) for one in line.placements) / float(line.unit.factor), 3)


def _line_status(line: InboundLine) -> InboundLineStatus:
    '''
        A line and how much of it was placed.

        Args:
            line (InboundLine): The line.
    '''
    return InboundLineStatus(sku = line.product.sku, lot = line.lot.lot_code if line.lot else None,
                             unit = line.unit.unit, quantity = float(line.quantity),
                             quantity_done = placed_of(line))


def find_request(
    db: Session,
    client: str,
    request_id: int
) -> InboundRequest:
    '''
        One of the client's receipts.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            request_id (int): The receipt.

        Raises:
            RegisterNotFoundError: REQUEST_NOT_FOUND, also for another client's.
    '''
    request = db.scalar(select(InboundRequest).where(InboundRequest.id == request_id,
                                                     InboundRequest.client == client))
    if request is None:
        raise RegisterNotFoundError(detail = InboundError.REQUEST_NOT_FOUND.value)
    return request


def inbound_status(
    db: Session,
    client: str,
    request_id: int
) -> InboundStatusOut:
    '''
        Where a receipt stands, as VENDER reads it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            request_id (int): The receipt.

        Returns:
            InboundStatusOut: Its status and, per line, how much was placed.
    '''
    request = find_request(db, client, request_id)
    return InboundStatusOut(request_id = str(request.id), reference = request.reference,
                            status = request.status, completed_at = request.completed_at,
                            lines = [_line_status(line) for line in request.lines])


def list_products(
    db: Session,
    client: str
) -> ProductsResponse:
    '''
        The client's products, by SKU, with their presentations.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            ProductsResponse: Each product.
    '''
    rows = db.scalars(select(Product).where(Product.client == client).order_by(Product.sku)).all()
    return ProductsResponse(items = [ProductOut(
        product_id = row.id, sku = row.sku, description = row.description, category = row.category,
        brand = row.brand, tracks_lot = row.tracks_lot, tracks_expiry = row.tracks_expiry,
        base_unit = row.base_unit, active = row.active,
        presentations = [PresentationOut(
            unit = unit.unit, factor = float(unit.factor), barcode = unit.barcode,
            length_cm = float(unit.length_cm), width_cm = float(unit.width_cm),
            height_cm = float(unit.height_cm), weight_kg = float(unit.weight_kg)
        ) for unit in row.units]
    ) for row in rows])
