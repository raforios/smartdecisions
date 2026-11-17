'''
    The client's catalog of products (Rafael, 16-nov-2026): one for the whole
    company, sent whole the first time and then only with its changes (new
    products, withdrawals and corrections). Receipts and orders are checked
    against it. A product withdrawn is never deleted: what it left in stock
    is still dispatched. A product that cannot be taken is set aside with
    its reason and the rest enters. It comes by API or in the template the
    client fills (Spanish headers, one row per presentation), uploaded
    through FILES.
'''
from datetime import date
import math

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import delete_stored_file, get_current_time_gmt, read_file_rows
from models.wms_inbound import Product, ProductUnit
from schemas.wms_inbound import (
    CATALOG_HEADER_TO_FIELD,
    YES_NO_LABELS,
    CatalogAccepted,
    CatalogFileIn,
    CatalogIn,
    CatalogItemIn,
    InboundError,
    LineRejected
)

PRESENTATION_FIELDS = ('factor', 'barcode', 'length_cm', 'width_cm', 'height_cm', 'weight_kg')
# The columns answered Sí or No.
YES_NO_FIELDS = ('tracks_lot', 'tracks_expiry', 'active')
# Rows of the template are reported with their Excel number: row 1 is the header.
FIRST_FILE_ROW = 2


def base_presentation(item: CatalogItemIn) -> str:
    '''
        The presentation the product's stock is kept in: the one of factor 1,
        else the smallest.

        Args:
            item (CatalogItemIn): The product as the catalog describes it.

        Returns:
            str: The presentation's name.
    '''
    return min(item.presentations, key = lambda one: (one.factor != 1, one.factor)).unit


def _missing_data(item: CatalogItemIn) -> bool:
    '''
        Whether a product to keep lacks what the catalog requires of it: its
        description, whether it tracks lot and expiry, and a presentation.

        Args:
            item (CatalogItemIn): The product.
    '''
    return (item.description is None or item.tracks_lot is None
            or item.tracks_expiry is None or not item.presentations)


def _save_product(
    product: Product,
    item: CatalogItemIn
) -> None:
    '''
        Writes the catalog's data on the product: its presentations are added
        or corrected, never dropped (a stock line may still name one).

        Args:
            product (Product): The row, new or recorded.
            item (CatalogItemIn): The product as the catalog describes it.
    '''
    for field in ('description', 'category', 'brand', 'tracks_lot', 'tracks_expiry'):
        setattr(product, field, getattr(item, field))
    product.base_unit = base_presentation(item)
    product.active = True
    units = {unit.unit: unit for unit in product.units}
    # A presentation sent twice counts once: the last one says it.
    for presentation in {one.unit: one for one in item.presentations}.values():
        unit = units.get(presentation.unit)
        if unit is None:
            unit = ProductUnit(unit = presentation.unit)
            product.units.append(unit)
        for field in PRESENTATION_FIELDS:
            setattr(unit, field, getattr(presentation, field))


def _reason(
    item: CatalogItemIn,
    product: Product | None,
    seen: set[str]
) -> InboundError | None:
    '''
        Why a product of the message cannot be taken, if it cannot.

        Args:
            item (CatalogItemIn): The product.
            product (Product | None): Its row, when recorded.
            seen (set[str]): The SKUs already taken from this message.
    '''
    if item.sku in seen:
        return InboundError.SKU_REPEATED
    if not item.active:
        return None if product is not None else InboundError.PRODUCT_NOT_FOUND
    return InboundError.PRODUCT_DATA_REQUIRED if _missing_data(item) else None


def _take(
    db: Session,
    client: str,
    numbered: list[tuple[int, CatalogItemIn]],
    sent: tuple[str, date]
) -> CatalogAccepted:
    '''
        Takes products into the client's catalog, each with its number in
        the message (its place, or its row in the template).

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            numbered (list[tuple[int, CatalogItemIn]]): The products.
            sent (tuple[str, date]): Who sends them and the date of the catalog.

        Returns:
            CatalogAccepted: How many were created, corrected and withdrawn,
                and those set aside with their reason.
    '''
    recorded = {row.sku: row for row in db.scalars(select(Product).where(
        Product.client == client, Product.sku.in_({item.sku for _, item in numbered})))}
    counts = {'created': 0, 'updated': 0, 'withdrawn': 0}
    rejected, seen = [], set()
    for number, item in numbered:
        product = recorded.get(item.sku)
        reason = _reason(item, product, seen)
        if reason is not None:
            rejected.append(LineRejected(line_number = number, sku = item.sku, reason = reason))
            continue
        seen.add(item.sku)
        if not item.active:
            product.active = False
            product.updated_at = get_current_time_gmt()
            counts['withdrawn'] += 1
            continue
        if product is None:
            product = Product(client = client, sku = item.sku)
            db.add(product)
            counts['created'] += 1
        else:
            product.updated_at = get_current_time_gmt()
            counts['updated'] += 1
        _save_product(product, item)
    db.flush()
    user, document_date = sent
    message = (f'{user} sent the catalog of {client} ({document_date}): {counts["created"]} '
               f'new, {counts["updated"]} corrected, {counts["withdrawn"]} withdrawn, '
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
        Takes the products of a message into the client's catalog.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (CatalogIn): The catalog, whole or its changes.
            user (str): Who sends it.

        Returns:
            CatalogAccepted: How many were created, corrected and withdrawn,
                and those set aside with their reason.
    '''
    return _take(db, client, list(enumerate(data.items, start = 1)), (user, data.document_date))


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


def _text(value: object) -> str | None:
    '''
        A cell read as text: a code typed as a number (`7771234500012`)
        comes without the `.0` a sheet reader adds.

        Args:
            value (object): The cell.
    '''
    cell = _cell(value)
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    return None if cell is None else str(cell)


def _yes_no(value: object) -> bool | str | None:
    '''
        A cell that takes Sí or No: the answer, None when empty, or the text
        as written when it is neither, so the product is refused.

        Args:
            value (object): The cell.
    '''
    cell = _cell(value)
    if cell is None or isinstance(cell, bool):
        return cell
    return YES_NO_LABELS.get(str(cell).lower(), str(cell))


def _row_fields(raw: dict) -> dict[str, object]:
    '''
        A row of the template, from its Spanish headers to the API fields. A
        header the contract does not know is ignored.

        Args:
            raw (dict): The row FILES read, keyed by header.
    '''
    return {CATALOG_HEADER_TO_FIELD[header.strip()]: value for header, value in raw.items()
            if isinstance(header, str) and header.strip() in CATALOG_HEADER_TO_FIELD}


# Each product of the template with the row where it starts.
NumberedItems = list[tuple[int, CatalogItemIn]]


def items_from_rows(raw_rows: list[dict]) -> tuple[NumberedItems, list[LineRejected]]:
    '''
        The products of the template: its rows grouped by code, the product's
        data from its first row and a presentation from each. A product whose
        cells do not make a valid one is set aside with the row where it
        starts; empty rows are skipped.

        Args:
            raw_rows (list[dict]): The rows FILES read.

        Returns:
            tuple: Each product with its first row, and those set aside.
    '''
    products: dict[str, dict] = {}
    rejected = []
    for number, raw in enumerate(raw_rows, start = FIRST_FILE_ROW):
        fields = _row_fields(raw)
        sku = _text(fields.get('sku'))
        if sku is None:
            if any(_cell(value) is not None for value in fields.values()):
                rejected.append(LineRejected(line_number = number, sku = '',
                                             reason = InboundError.PRODUCT_DATA_REQUIRED))
            continue
        entry = products.setdefault(sku, {'row': number, 'presentations': [], 'item': {
            'sku': sku, 'description': _text(fields.get('description')),
            'category': _text(fields.get('category')), 'brand': _text(fields.get('brand')),
            **{field: _yes_no(fields.get(field)) for field in YES_NO_FIELDS}}})
        if _text(fields.get('unit')) is not None:
            entry['presentations'].append({'unit': _text(fields.get('unit')),
                                           'barcode': _text(fields.get('barcode')),
                                           **{field: _cell(fields.get(field)) for field in
                                              PRESENTATION_FIELDS if field != 'barcode'}})
    numbered = []
    for sku, entry in products.items():
        item = {key: value for key, value in entry['item'].items() if value is not None}
        try:
            numbered.append((entry['row'], CatalogItemIn.model_validate(
                {**item, 'presentations': entry['presentations']})))
        except ValidationError:
            rejected.append(LineRejected(line_number = entry['row'], sku = sku,
                                         reason = InboundError.PRODUCT_DATA_INVALID))
    return numbered, rejected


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
        temporary).

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (CatalogFileIn): The file's key and the date of the catalog.
            user (str): Who uploads it.
            auth_token (str): The caller's Authorization header, for FILES.

        Returns:
            CatalogAccepted: What the catalog took and what was set aside,
                each with its row in the template.

        Raises:
            InvalidInputError: EMPTY_FILE.
    '''
    numbered, rejected = items_from_rows(read_file_rows(data.file_key, auth_token))
    if not numbered and not rejected:
        error_msg = f'Catalog file {data.file_key} of {client} has no products.'
        logger.warning(error_msg)
        raise InvalidInputError(detail = InboundError.EMPTY_FILE.value)
    result = _take(db, client, numbered, (user, data.document_date))
    result.rejected = sorted([*rejected, *result.rejected], key = lambda one: one.line_number)
    delete_stored_file(data.file_key, auth_token)
    return result
