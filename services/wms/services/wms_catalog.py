'''
    The client's catalog of products (Rafael, 16-nov-2026): one for the whole
    company, sent whole the first time and then only with its changes (new
    products, withdrawals and corrections). Receipts and orders are checked
    against it. A product withdrawn is never deleted: what it left in stock
    is still dispatched. A product that cannot be taken is set aside with
    its reason and the rest enters.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms_inbound import Product, ProductUnit
from schemas.wms_inbound import (
    CatalogAccepted,
    CatalogIn,
    CatalogItemIn,
    InboundError,
    LineRejected
)

PRESENTATION_FIELDS = ('factor', 'barcode', 'length_cm', 'width_cm', 'height_cm', 'weight_kg')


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
    recorded = {row.sku: row for row in db.scalars(select(Product).where(
        Product.client == client, Product.sku.in_({item.sku for item in data.items})))}
    counts = {'created': 0, 'updated': 0, 'withdrawn': 0}
    rejected, seen = [], set()
    for number, item in enumerate(data.items, start = 1):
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
    message = (f'{user} sent the catalog of {client} ({data.document_date}): {counts["created"]} '
               f'new, {counts["updated"]} corrected, {counts["withdrawn"]} withdrawn, '
               f'{len(rejected)} set aside.')
    logger.info(message)
    return CatalogAccepted(**counts, rejected = rejected)
