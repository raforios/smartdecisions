'''
    Receipts from VENDER and the products they describe.

    A receipt is accepted at once (202) and waits in the facilities of its
    city until the warehouse places it. Each line brings its product with
    all its presentations: an unknown product is created, a known one takes
    the data of the message. A resend under the same idempotency key answers
    the same and records nothing; another message under that key is refused.
    VENDER only learns whether a receipt was processed, never where it went.
'''
import hashlib

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Facility
from models.wms_inbound import InboundLine, InboundRequest, Lot, Product, ProductUnit
from schemas.wms_inbound import (
    InboundAccepted,
    InboundError,
    InboundIn,
    InboundLineIn,
    InboundLineStatus,
    InboundListResponse,
    InboundStatusOut,
    InboundSummary,
    PresentationOut,
    ProductIn,
    ProductOut,
    ProductsResponse
)

PRESENTATION_FIELDS = ('factor', 'barcode', 'length_cm', 'width_cm', 'height_cm', 'weight_kg')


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


def _check_line(line: InboundLineIn) -> None:
    '''
        Refuses a line that cannot be placed: its presentation is not one of
        its product's. Anything else VENDER sends is real inventory and is
        accepted (Rafael, 13-nov-2026).

        Args:
            line (InboundLineIn): The line received.

        Raises:
            InvalidInputError: UNKNOWN_UNIT.
    '''
    if line.unit not in {presentation.unit for presentation in line.product.presentations}:
        raise InvalidInputError(detail = InboundError.UNKNOWN_UNIT.value)


def base_presentation(data: ProductIn) -> str:
    '''
        The presentation the product's stock is kept in: the one of factor 1;
        without it, the one VENDER names as base if it sent it, else the
        smallest.

        Args:
            data (ProductIn): The product as VENDER describes it.

        Returns:
            str: The presentation's name.
    '''
    units = {presentation.unit: presentation for presentation in data.presentations}
    single = next((name for name, one in units.items() if one.factor == 1), None)
    if single:
        return single
    if data.base_unit in units:
        return data.base_unit
    return min(units.values(), key = lambda one: one.factor).unit


def save_product(
    db: Session,
    client: str,
    data: ProductIn
) -> Product:
    '''
        Creates the product or takes the data of the message: its
        presentations are added or corrected, never dropped (a stock line
        may still name one); its base is the presentation of factor 1.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (ProductIn): The product as VENDER describes it.

        Returns:
            Product: The row.
    '''
    product = db.scalar(select(Product).where(Product.client == client, Product.sku == data.sku))
    if product is None:
        product = Product(client = client, sku = data.sku)
        db.add(product)
    else:
        product.updated_at = get_current_time_gmt()
    for field in ('description', 'category', 'brand', 'tracks_lot', 'tracks_expiry'):
        setattr(product, field, getattr(data, field))
    product.base_unit = base_presentation(data)
    units = {unit.unit: unit for unit in product.units}
    # A presentation sent twice counts once: the last one says it.
    for presentation in {one.unit: one for one in data.presentations}.values():
        unit = units.get(presentation.unit)
        if unit is None:
            unit = ProductUnit(unit = presentation.unit)
            product.units.append(unit)
        for field in PRESENTATION_FIELDS:
            setattr(unit, field, getattr(presentation, field))
    db.flush()
    return product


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


def _accepted(request: InboundRequest) -> InboundAccepted:
    '''
        The immediate answer for a receipt.

        Args:
            request (InboundRequest): The receipt.
    '''
    return InboundAccepted(request_id = str(request.id), status = request.status,
                           lines_received = len(request.lines))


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
            InboundAccepted: The receipt's id, its status and its lines.

        Raises:
            InvalidInputError: IDEMPOTENCY_KEY_REQUIRED or a line's InboundError.
            RegisterAlreadyExistsError: DUPLICATE_REQUEST.
            RegisterNotFoundError: CITY_NOT_FOUND.
    '''
    if not idempotency_key or not idempotency_key.strip():
        raise InvalidInputError(detail = InboundError.IDEMPOTENCY_KEY_REQUIRED.value)
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    sent = db.scalar(select(InboundRequest).where(
        InboundRequest.client == client, InboundRequest.idempotency_key == idempotency_key))
    if sent is not None:
        if sent.request_hash != digest:
            raise RegisterAlreadyExistsError(detail = InboundError.DUPLICATE_REQUEST.value)
        return _accepted(sent)
    if db.scalar(select(Facility.id).where(Facility.client == client,
                                           same_city(Facility.city, data.city))) is None:
        raise RegisterNotFoundError(detail = InboundError.CITY_NOT_FOUND.value)
    for line in data.lines:
        _check_line(line)
    request = InboundRequest(
        client = client, city = data.city.strip(), kind = data.kind, reference = data.reference,
        document_date = data.document_date, idempotency_key = idempotency_key,
        supplier_code = data.supplier.code if data.supplier else None,
        supplier_name = data.supplier.name if data.supplier else None,
        request_hash = digest, received_by = user)
    for index, line in enumerate(data.lines):
        product = save_product(db, client, line.product)
        unit = next(one for one in product.units if one.unit == line.unit)
        request.lines.append(InboundLine(line_number = index + 1, product_id = product.id,
                                         unit_id = unit.id, lot = _lot(db, product, line),
                                         quantity = line.quantity))
    db.add(request)
    db.flush()
    message = f'{user} sent receipt {data.reference} ({request.id}) for {client} in {data.city}.'
    logger.info(message)
    return _accepted(request)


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


def list_inbound(
    db: Session,
    client: str,
    city: str | None
) -> InboundListResponse:
    '''
        The client's receipts, of a city when given, the latest first.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            city (str | None): Only this city's.

        Returns:
            InboundListResponse: Each with its lines.
    '''
    query = select(InboundRequest).where(InboundRequest.client == client)
    if city:
        query = query.where(same_city(InboundRequest.city, city))
    rows = db.scalars(query.order_by(InboundRequest.id.desc())).all()
    return InboundListResponse(items = [InboundSummary(
        request_id = str(row.id), kind = row.kind, city = row.city, reference = row.reference,
        document_date = row.document_date, supplier_name = row.supplier_name, status = row.status,
        received_at = row.received_at, lines = [_line_status(line) for line in row.lines]
    ) for row in rows])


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
        base_unit = row.base_unit,
        presentations = [PresentationOut(
            unit = unit.unit, factor = float(unit.factor), barcode = unit.barcode,
            length_cm = float(unit.length_cm), width_cm = float(unit.width_cm),
            height_cm = float(unit.height_cm), weight_kg = float(unit.weight_kg)
        ) for unit in row.units]
    ) for row in rows])
