'''
    Receipts from VENDER (the contract with VENDER).

    A receipt is of one supplier into one warehouse: the warehouse of the
    layout matched to VENDER's warehouse of the code it names. It is
    accepted at once (202) and waits there until the warehouse places it.
    Each line names a product of the catalog by its SKU, with how many units
    and packages; a line that cannot enter (a product out of the catalog or
    of another supplier, no quantity, an expiry that is not its lot's) is set
    aside with its reason and the rest enters. When VENDER sends an
    idempotency key, a resend under it answers the same and records nothing;
    another message under that key is refused. A receipt refused whole is an
    answer like any other (REJECTED with its reason), never an HTTP error, so
    the record of what VENDER sent keeps it. VENDER only learns whether a
    receipt was processed, never where it went.
'''
import hashlib
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Warehouse
from models.wms_inbound import InboundLine, InboundRequest, Lot, Product, Supplier
from models.wms_outbound import OutboundLine, OutboundOrder
from schemas.wms_inbound import (
    DocumentIn,
    DocumentLineIn,
    InboundAccepted,
    InboundError,
    InboundIn,
    InboundStatus,
    InboundStatusOut,
    LineProgress,
    LineRejected,
    ProductOut,
    ProductsResponse
)
from services.wms_vender import document_warehouse, find_supplier


# The outer measures of a product's unit and package.
MEASURE_FIELDS = ('length_cm_uni', 'width_cm_uni', 'height_cm_uni', 'weight_kg_uni',
                  'length_cm_pack', 'width_cm_pack', 'height_cm_pack', 'weight_kg_pack')


def units_of(line: InboundLine | OutboundLine) -> float:
    '''
        A line in units: its packages times the product's factor plus its units.

        Args:
            line (InboundLine | OutboundLine): The line, with its product.
    '''
    return round(float(line.packages) * line.product.factor + float(line.units), 3)


def warehouse_code_of(warehouse: Warehouse) -> str:
    '''
        VENDER's code of a warehouse of the layout; empty if it was unmatched
        after the document came.

        Args:
            warehouse (Warehouse): The warehouse.
    '''
    return warehouse.vender_warehouse.code if warehouse.vender_warehouse else ''


def lot_of(
    db: Session,
    product: Product,
    code: str | None
) -> Lot | None:
    '''
        A product's lot by its code, if recorded.

        Args:
            db (Session): The database session.
            product (Product): The product.
            code (str | None): The lot's code.
    '''
    if not code:
        return None
    return db.scalar(select(Lot).where(Lot.product_id == product.id, Lot.lot_code == code))


def line_reason(
    db: Session,
    product: Product | None,
    supplier: Supplier,
    line: DocumentLineIn
) -> InboundError | None:
    '''
        Why a line of a receipt or an order cannot enter, if it cannot: its
        product is not in the catalog or is another supplier's, it brings no
        quantity, or its expiry is not the one its lot already has (both
        came from VENDER: they must match).

        Args:
            db (Session): The database session.
            product (Product | None): The line's product, when recorded.
            supplier (Supplier): The document's supplier.
            line (DocumentLineIn): The line received.
    '''
    if product is None:
        return InboundError.PRODUCT_NOT_IN_CATALOG
    if product.supplier_id != supplier.id:
        return InboundError.OTHER_SUPPLIER
    if line.units + line.packages <= 0:
        return InboundError.QUANTITY_REQUIRED
    lot = lot_of(db, product, line.lot)
    if (lot is not None and lot.expiry_date is not None and line.expiry_date is not None
            and lot.expiry_date != line.expiry_date):
        return InboundError.EXPIRY_MISMATCH
    return None


def products_of(
    db: Session,
    client: str,
    data: DocumentIn
) -> dict[str, Product]:
    '''
        The products a document names, by SKU.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (DocumentIn): The receipt or order.
    '''
    return {row.sku: row for row in db.scalars(select(Product).where(
        Product.client == client, Product.sku.in_({line.sku for line in data.items})))}


def _lot(
    db: Session,
    product: Product,
    line: DocumentLineIn
) -> Lot | None:
    '''
        The line's lot, created the first time; its expiry comes from the
        message when the lot had none.

        Args:
            db (Session): The database session.
            product (Product): The product.
            line (DocumentLineIn): The line received.
    '''
    if not line.lot:
        return None
    lot = lot_of(db, product, line.lot)
    if lot is None:
        lot = Lot(product_id = product.id, lot_code = line.lot)
        db.add(lot)
    lot.expiry_date = lot.expiry_date or line.expiry_date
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
    data: InboundIn,
    supplier: Supplier
) -> tuple[list[tuple[int, DocumentLineIn, Product]], list[LineRejected]]:
    '''
        The lines of a receipt that enter, each with its number and product,
        and those set aside with their reason. A product withdrawn from the
        catalog receives nothing more.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt.
            supplier (Supplier): Its supplier.
    '''
    products = products_of(db, client, data)
    entering, rejected = [], []
    for number, line in enumerate(data.items, start = 1):
        product = products.get(line.sku)
        if product is not None and not product.active:
            product = None
        reason = line_reason(db, product, supplier, line)
        if reason is None:
            entering.append((number, line, product))
        else:
            rejected.append(LineRejected(line_number = number, code = line.sku, reason = reason))
    return entering, rejected


def _lines(
    db: Session,
    entering: list[tuple[int, DocumentLineIn, Product]]
) -> list[InboundLine]:
    '''
        The lines of a receipt that enter, with their lot.

        Args:
            db (Session): The database session.
            entering (list): Each line with its number and product.
    '''
    return [InboundLine(line_number = number, product_id = product.id,
                        lot = _lot(db, product, line), units = line.units,
                        packages = line.packages)
            for number, line, product in entering]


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


@dataclass(frozen = True)
class DocumentCheck:
    '''
        What a receipt or an order from VENDER finds before it enters: the
        hash of what arrived, what was recorded under its key, its warehouse
        and its supplier, and why it is refused whole, if it is.
    '''
    digest: str
    sent: InboundRequest | OutboundOrder | None
    warehouse: Warehouse | None
    supplier: Supplier | None
    refused: InboundError | None


def check_document(
    db: Session,
    target: tuple[str, type[InboundRequest] | type[OutboundOrder]],
    data: DocumentIn,
    idempotency_key: str | None
) -> DocumentCheck:
    '''
        Checks a receipt or an order as a whole: another message under a key
        already used (DUPLICATE_REQUEST), a warehouse code no warehouse of the
        layout is matched to (WAREHOUSE_NOT_MATCHED) or a supplier not
        received (SUPPLIER_NOT_FOUND) refuse it whole, the first that applies.

        Args:
            db (Session): The database session.
            target (tuple): The company the token names and the kind of
                message (InboundRequest or OutboundOrder).
            data (DocumentIn): The message.
            idempotency_key (str | None): The `Idempotency-Key` header.

        Returns:
            DocumentCheck: What it found, with the reason when it is refused.
    '''
    client, model = target
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    key = clean_key(idempotency_key)
    sent = db.scalar(select(model).where(model.client == client,
                                         model.idempotency_key == key)) if key else None
    warehouse = document_warehouse(db, client, data.warehouse_code)
    supplier = find_supplier(db, client, data.supplier)
    refused = next((reason for reason, failed in (
        (InboundError.DUPLICATE_REQUEST, sent is not None and sent.request_hash != digest),
        (InboundError.WAREHOUSE_NOT_MATCHED, warehouse is None),
        (InboundError.SUPPLIER_NOT_FOUND, supplier is None)) if failed), None)
    if refused is not None:
        error_msg = (f'{model.__tablename__} message of {client} for warehouse '
                     f'{data.warehouse_code} refused whole: {refused.value}.')
        logger.warning(error_msg)
    return DocumentCheck(digest, sent, warehouse, supplier, refused)


def clean_key(idempotency_key: str | None) -> str | None:
    '''
        The idempotency key as recorded: none when VENDER sent none.

        Args:
            idempotency_key (str | None): The `Idempotency-Key` header.
    '''
    return idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None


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
            idempotency_key (str | None): The `Idempotency-Key` header, optional.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: The receipt's id, its status, its lines and those
                set aside; REJECTED with no id when none entered, or with the
                reason when it was refused whole.
    '''
    check = check_document(db, (client, InboundRequest), data, idempotency_key)
    if check.refused is not None:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = [], reason = check.refused)
    warehouse, supplier = check.warehouse, check.supplier
    entering, rejected = _sort_lines(db, client, data, supplier)
    if check.sent is not None:
        return _accepted(check.sent, still_rejected(check.sent, rejected))
    if not entering:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = rejected)
    request = InboundRequest(
        client = client, warehouse_id = warehouse.id, supplier_id = supplier.id,
        document_date = data.document_date, description = data.description,
        idempotency_key = clean_key(idempotency_key), request_hash = check.digest,
        received_by = user)
    request.lines.extend(_lines(db, entering))
    db.add(request)
    db.flush()
    message = (f'{user} sent receipt {request.id} of {supplier.code} into warehouse '
               f'{warehouse.code} for {client}; {len(rejected)} line(s) set aside.')
    logger.info(message)
    return _accepted(request, rejected)


def placed_of(line: InboundLine) -> float:
    '''
        How many units of a line were placed.

        Args:
            line (InboundLine): The line.
    '''
    return round(sum(float(one.quantity) for one in line.placements), 3)


def line_progress(line: InboundLine) -> LineProgress:
    '''
        A line and how much of it was placed.

        Args:
            line (InboundLine): The line.
    '''
    return LineProgress(sku = line.product.sku, name = line.product.name,
                        lot = line.lot.lot_code if line.lot else None,
                        units = float(line.units), packages = float(line.packages),
                        quantity = units_of(line), quantity_done = placed_of(line))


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
    return InboundStatusOut(request_id = str(request.id), supplier = request.supplier.code,
                            warehouse_code = warehouse_code_of(request.warehouse),
                            status = request.status, completed_at = request.completed_at,
                            lines = [line_progress(line) for line in request.lines])


def list_products(
    db: Session,
    client: str
) -> ProductsResponse:
    '''
        The client's products, by SKU, with their supplier and measures.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            ProductsResponse: Each product.
    '''
    rows = db.scalars(select(Product).where(Product.client == client).order_by(Product.sku)).all()
    return ProductsResponse(items = [ProductOut(
        product_id = row.id, vender_id = row.vender_id, sku = row.sku, name = row.name,
        supplier_code = row.supplier.code, supplier_name = row.supplier.name,
        factor = row.factor, barcode = row.barcode, active = row.active,
        stock_min_uni = None if row.stock_min_uni is None else float(row.stock_min_uni),
        stock_max_uni = None if row.stock_max_uni is None else float(row.stock_max_uni),
        **{field: float(getattr(row, field)) for field in MEASURE_FIELDS}
    ) for row in rows])
