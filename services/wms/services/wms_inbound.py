'''
    Receipts from VENDER (the contract with VENDER).

    A receipt is of one supplier into one of VENDER's warehouses, by its
    code. It is accepted at once (202) and placed by itself in the warehouse
    of the layout matched to that one when it is in use; until then it
    waits for it.
    Each line names a product of the catalog by its SKU, with how many units
    and packages; a line that cannot enter (a product out of the catalog or
    of another supplier, no quantity, an expiry that is not its lot's) is set
    aside with its reason and the rest enters. VENDER's id of the receipt
    tells a resend from a new one (`wms_placement`). A receipt refused whole
    is an answer like any other (REJECTED with its reason), never an HTTP
    error, so the record of what VENDER sent keeps it. VENDER only learns
    whether a receipt was processed, never where it went.
'''
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import VenderWarehouse
from models.wms_inbound import InboundLine, InboundRequest, Lot, Product, Supplier
from models.wms_outbound import OutboundLine
from schemas.wms_inbound import (
    DocumentBody,
    DocumentMark,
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
from services.wms_vender import find_supplier, find_vender_warehouse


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
    data: DocumentBody
) -> dict[str, Product]:
    '''
        The products a document names, by SKU.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (DocumentBody): The receipt or order.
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


def receipt_lines(
    db: Session,
    client: str,
    data: DocumentBody,
    supplier: Supplier
) -> tuple[list[tuple[int, DocumentLineIn, Product]], list[LineRejected]]:
    '''
        The lines of a receipt that enter, each with its number and product,
        and those set aside with their reason. A product withdrawn from the
        catalog receives nothing more.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (DocumentBody): The receipt.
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


def build_lines(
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


@dataclass(frozen = True)
class DocumentCheck:
    '''
        What a receipt or an order from VENDER finds before it enters:
        VENDER's warehouse and its supplier, and why it is refused whole, if
        it is.
    '''
    vender_warehouse: VenderWarehouse | None
    supplier: Supplier | None
    refused: InboundError | None


def check_document(
    db: Session,
    client: str,
    data: DocumentBody
) -> DocumentCheck:
    '''
        Checks a receipt or an order as a whole: a warehouse code VENDER
        never sent (WAREHOUSE_NOT_FOUND) or a supplier not received
        (SUPPLIER_NOT_FOUND) refuse it whole, the first that applies.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (DocumentBody): The message.

        Returns:
            DocumentCheck: What it found, with the reason when it is refused.
    '''
    vender_warehouse = find_vender_warehouse(db, client, data.warehouse_code)
    supplier = find_supplier(db, client, data.supplier)
    refused = next((reason for reason, failed in (
        (InboundError.WAREHOUSE_NOT_FOUND, vender_warehouse is None),
        (InboundError.SUPPLIER_NOT_FOUND, supplier is None)) if failed), None)
    if refused is not None:
        error_msg = (f'Document of {data.document_date} of {client} for warehouse '
                     f'{data.warehouse_code} refused whole: {refused.value}.')
        logger.warning(error_msg)
    return DocumentCheck(vender_warehouse, supplier, refused)


def record_receipt(
    db: Session,
    author: tuple[str, str],
    data: DocumentBody,
    mark: DocumentMark
) -> InboundAccepted:
    '''
        Records a new receipt, waiting to be placed: one VENDER sends or one
        the warehouse registers directly.

        Args:
            db (Session): The database session.
            author (tuple[str, str]): The company the token names and who sends it.
            data (DocumentBody): The receipt.
            mark (DocumentMark): VENDER's id, the initial load and whether it is direct.

        Returns:
            InboundAccepted: The receipt's id, its status, its lines and those
                set aside; REJECTED with no id when none entered, or with the
                reason when it was refused whole.
    '''
    client, user = author
    check = check_document(db, client, data)
    if check.refused is not None:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = [], reason = check.refused)
    vender_warehouse, supplier = check.vender_warehouse, check.supplier
    entering, rejected = receipt_lines(db, client, data, supplier)
    if not entering:
        return InboundAccepted(request_id = None, status = InboundStatus.REJECTED,
                               lines_received = 0, lines_rejected = rejected)
    request = InboundRequest(
        client = client, vender_warehouse_id = vender_warehouse.id, supplier_id = supplier.id,
        document_date = data.document_date, description = data.description,
        vender_id = mark.vender_id, initial_load = mark.initial_load, direct = mark.direct,
        received_by = user)
    request.lines.extend(build_lines(db, entering))
    db.add(request)
    db.flush()
    message = (f'{user} sent receipt {request.id} ({mark.vender_id or "direct"}) of '
               f'{supplier.code} into VENDER warehouse {vender_warehouse.code} for {client}; '
               f'{len(rejected)} line(s) set aside.')
    logger.info(message)
    return _accepted(request, rejected)


def receive_inbound(
    db: Session,
    client: str,
    data: InboundIn,
    user: str
) -> InboundAccepted:
    '''
        Records a new receipt from VENDER, waiting to be placed.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (InboundIn): The receipt, with an id VENDER never sent before.
            user (str): VENDER's technical user.

        Returns:
            InboundAccepted: As `record_receipt`.
    '''
    return record_receipt(db, (client, user), data,
                          DocumentMark(data.vender_id, initial_load = data.initial_load))


def placed_of(line: InboundLine) -> float:
    '''
        How many units of a line are placed: what went into a location,
        less what a resend that lowered it took back.

        Args:
            line (InboundLine): The line.
    '''
    return round(sum(float(one.quantity) if one.to_level_id else -float(one.quantity)
                     for one in line.placements), 3)


def consumed_of(line: InboundLine) -> float:
    '''
        How many units of a line are no longer waiting: placed, or taken out
        by an order before the walk of an initial load found them.

        Args:
            line (InboundLine): The line.
    '''
    return round(placed_of(line) + sum(float(one.quantity) for one in line.unlocated), 3)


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
                            warehouse_code = request.vender_warehouse.code,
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
