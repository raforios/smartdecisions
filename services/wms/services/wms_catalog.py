'''
    The client's catalog of products (the contract with VENDER): one for
    the whole company, each product of one supplier, with how many units its
    package holds and the measures of both. Receipts and orders are checked
    against it.

    It always comes whole: a product it no longer has is withdrawn, never deleted, so what
    it left in stock is still dispatched; one that comes back is taken again.
    A product is found by VENDER's id, so a SKU changed in VENDER reaches the
    same product. One that cannot be taken is set aside with its reason and
    the rest enters. It comes by API or in the template the client fills
    (Spanish headers, one row per product), uploaded through FILES.
'''
import math

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from core.files_client import delete_stored_file, read_file_rows
from models.wms_inbound import Product, Supplier
from schemas.wms_inbound import (
    CATALOG_HEADER_TO_FIELD,
    CatalogAccepted,
    CatalogFileIn,
    CatalogIn,
    CatalogItemIn,
    InboundError,
    LineRejected
)
from services.wms_vender import Ledger

# The product's data as the catalog gives it, besides its supplier.
PRODUCT_FIELDS = ('vender_id', 'sku', 'factor', 'barcode',
                  'length_cm_uni', 'width_cm_uni', 'height_cm_uni', 'weight_kg_uni',
                  'length_cm_pack', 'width_cm_pack', 'height_cm_pack', 'weight_kg_pack',
                  'stock_min_uni', 'stock_max_uni')
# Rows of the template are reported with their Excel number: row 1 is the header.
FIRST_FILE_ROW = 2


def _save(
    product: Product,
    item: CatalogItemIn,
    supplier: Supplier,
    old_sku: str | None
) -> None:
    '''
        Writes the catalog's data on the product, taken again if it was
        withdrawn; a name not given keeps the one it had; a SKU changed under
        the same id is logged, its trace.

        Args:
            product (Product): The row, new or recorded.
            item (CatalogItemIn): The product as the catalog describes it.
            supplier (Supplier): Its supplier.
            old_sku (str | None): The SKU it had, when recorded.
    '''
    for field in PRODUCT_FIELDS:
        setattr(product, field, getattr(item, field))
    if item.name is not None:
        product.name = item.name
    product.supplier = supplier
    product.active = True
    if old_sku is not None and old_sku != item.sku:
        message = (f'Product of {product.client}: VENDER id {item.vender_id} changed its SKU '
                   f'from {old_sku} to {item.sku}.')
        logger.info(message)


def _range_invalid(item: CatalogItemIn) -> bool:
    '''
        Whether a product's maximum stock is below its minimum.

        Args:
            item (CatalogItemIn): The product as the catalog describes it.
    '''
    return (item.stock_min_uni is not None and item.stock_max_uni is not None
            and item.stock_max_uni < item.stock_min_uni)


def _withdraw_absent(
    recorded: list[Product],
    present: set[int]
) -> int:
    '''
        Withdraws the products the catalog no longer has.

        Args:
            recorded (list[Product]): The client's products.
            present (set[int]): VENDER's ids the catalog brought.

        Returns:
            int: How many were withdrawn.
    '''
    absent = [one for one in recorded if one.active and one.vender_id not in present]
    for product in absent:
        product.active = False
        product.updated_at = get_current_time_gmt()
    return len(absent)


def _take(
    db: Session,
    client: str,
    numbered: list[tuple[int, CatalogItemIn]],
    sent: tuple[str, set[int]]
) -> CatalogAccepted:
    '''
        Takes the whole catalog, each product with its number in the message
        (its place, or its row in the template); what it no longer has is
        withdrawn.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            numbered (list[tuple[int, CatalogItemIn]]): The products.
            sent (tuple[str, set[int]]): Who sends it, and VENDER's ids of the
                rows of the template that were set aside, still in the catalog.

        Returns:
            CatalogAccepted: How many were created, updated and withdrawn,
                and those set aside with their reason.
    '''
    recorded = list(db.scalars(select(Product).where(Product.client == client)))
    ledger = Ledger.of(recorded, 'sku')
    suppliers = {row.code: row for row in db.scalars(select(Supplier).where(
        Supplier.client == client))}
    counts = {'created': 0, 'updated': 0, 'withdrawn': 0}
    rejected = []
    for number, item in numbered:
        product, reason = ledger.match(item.vender_id, item.sku)
        if reason is None and item.supplier not in suppliers:
            reason = InboundError.SUPPLIER_NOT_FOUND
        if reason is None and _range_invalid(item):
            reason = InboundError.STOCK_RANGE_INVALID
        if reason is not None:
            rejected.append(LineRejected(line_number = number, code = item.sku, reason = reason))
            continue
        old_sku = product.sku if product is not None else None
        counts['created' if product is None else 'updated'] += 1
        if product is None:
            product = Product(client = client)
            db.add(product)
        else:
            product.updated_at = get_current_time_gmt()
        _save(product, item, suppliers[item.supplier], old_sku)
        ledger.take(product, old_sku, item.sku)
    # A product sent but set aside is still in the catalog: only the absent go.
    counts['withdrawn'] = _withdraw_absent(
        recorded, {item.vender_id for _, item in numbered} | sent[1])
    db.flush()
    message = (f'{sent[0]} sent the catalog of {client}: {counts["created"]} new, '
               f'{counts["updated"]} updated, {counts["withdrawn"]} withdrawn, '
               f'{len(rejected)} set aside.')
    logger.info(message)
    return CatalogAccepted(**counts, rejected = rejected)


def receive_catalog(
    db: Session,
    client: str,
    data: CatalogIn,
    user: str
) -> CatalogAccepted:
    '''
        Takes the products of a message as the client's catalog.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (CatalogIn): The whole catalog.
            user (str): Who sends it.

        Returns:
            CatalogAccepted: How many were created, updated and withdrawn,
                and those set aside with their reason.
    '''
    return _take(db, client, list(enumerate(data.items, start = 1)), (user, set()))


def _cell(value: object) -> object | None:
    '''
        A cell as the template holds it: an empty one (nothing, blank text,
        or the NaN a sheet reader leaves) is None; text comes trimmed.

        Args:
            value (object): The cell.
    '''
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, str):
        return value.strip() or None
    return value


def _row_fields(raw: dict) -> dict[str, object]:
    '''
        A row of the template, from its Spanish headers to the API fields,
        without its empty cells. A header the contract does not know is
        ignored.

        Args:
            raw (dict): The row FILES read, keyed by header.
    '''
    fields = {CATALOG_HEADER_TO_FIELD[header.strip()]: _cell(value)
              for header, value in raw.items()
              if isinstance(header, str) and header.strip() in CATALOG_HEADER_TO_FIELD}
    return {field: value for field, value in fields.items() if value is not None}


def _vender_id(fields: dict[str, object]) -> set[int]:
    '''
        VENDER's id of a row set aside, when it can be read.

        Args:
            fields (dict[str, object]): The row's cells, by field.
    '''
    try:
        return {int(str(fields['vender_id']).split('.', maxsplit = 1)[0])}
    except (KeyError, ValueError):
        return set()


def items_from_rows(
    raw_rows: list[dict]
) -> tuple[list[tuple[int, CatalogItemIn]], list[LineRejected], set[int]]:
    '''
        The products of the template, one per row, each with its row number.
        A row whose cells do not make a valid product is set aside; empty
        rows are skipped.

        Args:
            raw_rows (list[dict]): The rows FILES read.

        Returns:
            tuple: Each product with its row, those set aside, and VENDER's
                ids of those set aside.
    '''
    numbered, rejected, unreadable = [], [], set()
    for number, raw in enumerate(raw_rows, start = FIRST_FILE_ROW):
        fields = _row_fields(raw)
        if not fields:
            continue
        try:
            numbered.append((number, CatalogItemIn.model_validate(fields)))
        except ValidationError:
            rejected.append(LineRejected(line_number = number, code = str(fields.get('sku', '')),
                                         reason = InboundError.PRODUCT_DATA_INVALID))
            unreadable |= _vender_id(fields)
    return numbered, rejected, unreadable


def receive_catalog_file(
    db: Session,
    client: str,
    data: CatalogFileIn,
    user: str,
    auth_token: str
) -> CatalogAccepted:
    '''
        Takes the catalog the client filled in the template: read through
        FILES and removed once its products are in (a staged upload is
        temporary). A row set aside still counts as sent: its product is not
        withdrawn.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (CatalogFileIn): The file's key.
            user (str): Who uploads it.
            auth_token (str): The caller's Authorization header, for FILES.

        Returns:
            CatalogAccepted: What the catalog took and what was set aside,
                each with its row in the template.

        Raises:
            InvalidInputError: EMPTY_FILE.
    '''
    numbered, rejected, unreadable = items_from_rows(read_file_rows(data.file_key, auth_token))
    if not numbered and not rejected:
        error_msg = f'Catalog file {data.file_key} of {client} has no products.'
        logger.warning(error_msg)
        raise InvalidInputError(detail = InboundError.EMPTY_FILE.value)
    result = _take(db, client, numbered, (user, unreadable))
    result.rejected = sorted([*rejected, *result.rejected], key = lambda one: one.line_number)
    delete_stored_file(data.file_key, auth_token)
    return result
