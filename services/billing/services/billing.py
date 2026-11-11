'''
    Pharmacy billing: the catalogue, the per-tenant settings and the document
    numbering, plus the few helpers the rest of the module shares.

    Everything here takes the database session as its first argument: the
    route resolves it through GET_DB_DEPENDENCY and hands it down, so nothing
    in the service reaches for a connection of its own. Reading and writing
    records goes through `billing_store`.
'''
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt, load_parameters
from models.billing import Branch, PointOfSale, Shop
from models.billing_catalog import Product
from models.billing_records import (
    LOTS_TABLE,
    OWNER_KEY,
    PRODUCT_SORT_KEY,
    PURCHASE_COUNTER_KEY,
    SALE_COUNTER_KEY,
    SETTINGS_TABLE
)
from schemas.billing import (
    BillingError,
    BillingSettings,
    ProductIn,
    ProductOut,
    ProductPatch,
    ProductsResponse,
    SettingsResponse
)
from schemas.billing_siat import InvoiceState
from schemas.billing_shop import InvoiceSettingsIn, ShopIn
from services.billing_catalog import (
    category_named,
    find_product,
    manufacturer_of,
    product_record,
    shop_products
)
from services.billing_shop import (
    find_shop,
    save_invoice_settings,
    save_shop,
    shop_of,
    working_point
)
from services.billing_store import (  # pylint: disable=unused-import
    SortBounds,
    delete_item,
    ensure_item,
    get_item,
    read_partition,
    take_counter as store_take_counter,
    write_item
)

# The decimals of every amount the shop records or shows: sales, till,
# purchases, returns and the dashboard read this one value.
MONEY_DECIMALS: int = load_parameters({'BILLING_AMOUNT_DECIMALS': int})[
    'BILLING_AMOUNT_DECIMALS']


def new_id() -> str:
    '''
        Identifier for a new item.

        Returns:
            str: A random UUID.
    '''
    return str(uuid4())


def now_iso() -> str:
    '''
        Current time in the service timezone, ISO 8601 to the second.

        Returns:
            str: Timestamp such as "2026-09-22T20:30:00-04:00".
    '''
    return get_current_time_gmt().isoformat(timespec = 'seconds')


def document_id(stamp: str | None = None) -> str:
    '''
        Identifier of a sale or purchase note.

        It starts with the timestamp so the sort key orders documents by the
        moment they were issued: a date window is then a bounded Query instead
        of a filter over the whole partition.

        Args:
            stamp (str | None): Issue time; now when absent.

        Returns:
            str: "<timestamp>#<uuid>".
    '''
    return f'{stamp or now_iso()}#{new_id()}'


def products_by_sku(
    db: Session,
    owner: str
) -> dict[str, dict[str, Any]]:
    '''
        The catalogue keyed by SKU.

        One read serves a whole note: a query per line turned a basket of
        twelve items into twelve round trips before anything was charged.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.

        Returns:
            dict[str, dict[str, Any]]: {sku: product item}.
    '''
    shop = find_shop(db, owner)
    return ({product.sku: product_record(product) for product in shop_products(db, shop)}
            if shop else {})


def date_window(
    date_from: str | None,
    date_to: str | None
) -> dict[str, str] | None:
    '''
        A pair of days as bounds on a document sort key.

        The key is "<timestamp>#<uuid>", so the upper bound has to sit after
        every stamp of its day — otherwise the last sales of the day fall
        outside their own window.

        Args:
            date_from (str | None): First day, ISO date.
            date_to (str | None): Last day, ISO date.

        Returns:
            dict[str, str] | None: Bounds for `read_partition`, or None.
    '''
    if not date_from and not date_to:
        return None
    bounds: dict[str, str] = {}
    if date_from:
        bounds['from'] = date_from
    if date_to:
        bounds['to'] = f'{date_to}T23:59:59\uffff'
    return bounds


# --- settings and numbering --------------------------------------------------

def get_settings(
    db: Session,
    owner: str
) -> SettingsResponse:
    '''
        The shop's parameters as one record, or SETTINGS_NOT_FOUND. Read from
        the relational model (shop, invoicing settings and the branch and
        point of sale it sells from) for the services that have not moved to
        it yet; it goes away when they do.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.

        Returns:
            SettingsResponse: Settings plus the current counters.

        Raises:
            RegisterNotFoundError: The pharmacy has not been set up yet.
    '''
    shop = find_shop(db, owner)
    if shop is None:
        raise RegisterNotFoundError(detail = BillingError.SETTINGS_NOT_FOUND.value)
    branch, point = working_point(shop)
    invoicing = shop.invoice_settings
    return SettingsResponse(
        trade_name = shop.trade_name, document = invoicing.nit, address = branch.address,
        phone = branch.phone, municipality = branch.municipality,
        sale_series = shop.sale_series, purchase_series = shop.purchase_series,
        discounts_enabled = shop.discounts_enabled, ticket_width = invoicing.ticket_width,
        ticket_footer = invoicing.ticket_footer, branch = branch.sin_code,
        point_of_sale = point.sin_code, buyer_required = invoicing.buyer_required,
        invoicing_enabled = invoicing.invoicing_enabled,
        cash_alert_time = shop.cash_alert_time,
        send_to_smartdecisions = shop.send_to_smartdecisions,
        next_sale_number = _peek_counter(db, owner, SALE_COUNTER_KEY),
        next_purchase_number = _peek_counter(db, owner, PURCHASE_COUNTER_KEY)
    )


def save_settings(
    db: Session,
    owner: str,
    settings: BillingSettings
) -> SettingsResponse:
    '''
        Stores the shop's parameters given as one record into the relational
        model, for what still speaks that record (the tests of the services
        that have not moved yet); it goes away with them. The branch and
        point of sale named become the ones the shop sells from.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            settings (BillingSettings): Parameters as edited.

        Returns:
            SettingsResponse: What was stored.
    '''
    existing = find_shop(db, owner)
    # The record has no expense series: an existing shop keeps its own.
    kept = {'expense_series': existing.expense_series} if existing else {}
    save_shop(db, owner, ShopIn(
        trade_name = settings.trade_name, sale_series = settings.sale_series,
        purchase_series = settings.purchase_series,
        discounts_enabled = settings.discounts_enabled,
        send_to_smartdecisions = settings.send_to_smartdecisions,
        cash_alert_time = settings.cash_alert_time, **kept
    ), owner)
    shop = shop_of(db, owner)
    current = shop.invoice_settings
    save_invoice_settings(db, owner, InvoiceSettingsIn(
        invoicing_enabled = settings.invoicing_enabled, modality = current.modality,
        nit = settings.document, business_name = current.business_name,
        buyer_required = settings.buyer_required, ticket_width = settings.ticket_width,
        ticket_footer = settings.ticket_footer
    ), owner)
    _sell_from(shop, settings)
    db.flush()
    message = f'Pharmacy settings stored for {owner}.'
    logger.info(message)
    return get_settings(db, owner)


def _sell_from(
    shop: Shop,
    settings: BillingSettings
) -> None:
    '''
        Makes the branch and point of sale the settings name the only active
        ones, creating them if missing, with the branch's address, phone and
        municipality.

        Args:
            shop (Shop): The shop.
            settings (BillingSettings): Parameters as edited.
    '''
    branch = next((branch for branch in shop.branches if branch.sin_code == settings.branch),
                  None)
    if branch is None:
        branch = Branch(sin_code = settings.branch, name = settings.trade_name)
        shop.branches.append(branch)
    branch.address, branch.phone = settings.address, settings.phone
    branch.municipality = settings.municipality
    point = next((point for point in branch.points_of_sale
                  if point.sin_code == settings.point_of_sale), None)
    if point is None:
        point = PointOfSale(sin_code = settings.point_of_sale)
        branch.points_of_sale.append(point)
    for other in (each for each_branch in shop.branches for each in each_branch.points_of_sale):
        other.is_active = other is point
    branch.is_active = True


def _peek_counter(
    db: Session,
    owner: str,
    counter_key: str
) -> int:
    '''
        The number the next document will take, without consuming it.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            counter_key (str): Which counter.

        Returns:
            int: Next number, 1 when nothing was issued yet.
    '''
    stored = get_item(db, SETTINGS_TABLE, owner, counter_key) or {}
    return int(stored.get('last_number', 0)) + 1


def next_number(
    db: Session,
    owner: str,
    counter_key: str,
    series: str
) -> str:
    '''
        Takes the next number of one counter, atomically.

        Each pharmacy numbers its own documents, and two tills selling at the
        same second must not both get number 41 — so the counter row stays
        locked until the transaction that took it ends.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            counter_key (str): Which counter.
            series (str): Prefix the pharmacy prints, e.g. "A".

        Returns:
            str: Formatted number, e.g. "A-000041".
    '''
    return f'{series}-{take_counter(db, owner, counter_key):06d}'


def take_counter(
    db: Session,
    owner: str,
    counter_key: str
) -> int:
    '''
        Takes the next value of one counter, atomically, unformatted.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            counter_key (str): Which counter.

        Returns:
            int: The value taken, 1 the first time.
    '''
    return store_take_counter(db, owner, counter_key)


# --- catalogue ---------------------------------------------------------------

def create_product(
    db: Session,
    owner: str,
    product: ProductIn
) -> ProductOut:
    '''
        Registers a SKU.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            product (ProductIn): The SKU as registered.

        Returns:
            ProductOut: The stored product, with no stock yet.

        Raises:
            RegisterAlreadyExistsError: The SKU is already in the catalogue.
    '''
    shop = shop_of(db, owner)
    if find_product(db, shop, product.sku) is not None:
        raise RegisterAlreadyExistsError(detail = BillingError.SKU_ALREADY_EXISTS.value)

    fields = product.model_dump(mode = 'json', exclude = {'manufacturer_id', 'category'})
    stored = Product(shop_id = shop.id, **fields,
                     manufacturer = manufacturer_of(db, shop, product.manufacturer_id),
                     category = category_named(db, shop, product.category))
    db.add(stored)
    db.flush()
    message = f'Product {product.sku} registered for {owner}.'
    logger.info(message)
    return ProductOut(**product_record(stored))


def update_product(
    db: Session,
    owner: str,
    sku: str,
    patch: ProductPatch
) -> ProductOut:
    '''
        Changes what a SKU says about itself. The SKU is not among them.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product to change.
            patch (ProductPatch): Fields to change.

        Returns:
            ProductOut: The product after the change.

        Raises:
            RegisterNotFoundError: No such SKU in this pharmacy.
    '''
    shop = shop_of(db, owner)
    stored = find_product(db, shop, sku)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)

    changes = patch.model_dump(mode = 'json', exclude_none = True)
    if 'manufacturer_id' in changes:
        stored.manufacturer = manufacturer_of(db, shop, changes.pop('manufacturer_id'))
    if 'category' in changes:
        stored.category = category_named(db, shop, changes.pop('category'))
    for field, value in changes.items():
        setattr(stored, field, value)
    stored.updated_at = get_current_time_gmt()
    db.flush()
    message = f'Product {sku} of {owner} updated: {sorted(patch.model_dump(exclude_none = True))}.'
    logger.info(message)
    return ProductOut(**product_record(stored))


def list_products(
    db: Session,
    owner: str,
    only_active: bool = False
) -> ProductsResponse:
    '''
        The catalogue with the stock its lots add up to.

        One query for the products and one for every lot of the pharmacy: the
        alternative — a query per SKU — turned a shelf of six hundred articles
        into six hundred round trips.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            only_active (bool): Leave out what was deactivated.

        Returns:
            ProductsResponse: Catalogue with availability.
    '''
    products = list(products_by_sku(db, owner).values())
    lots = read_partition(db, LOTS_TABLE, owner)

    by_sku: dict[str, list[dict[str, Any]]] = {}
    for lot in lots:
        if lot.get('quantity_remaining', 0) > 0:
            by_sku.setdefault(lot['sku'], []).append(lot)

    items: list[ProductOut] = []
    for stored in sorted(products, key = lambda row: row[PRODUCT_SORT_KEY]):
        if only_active and not stored.get('is_active', True):
            continue
        items.append(_product_out(stored, by_sku.get(stored[PRODUCT_SORT_KEY], [])))

    return ProductsResponse(items = items, total = len(items))


def get_product(
    db: Session,
    owner: str,
    sku: str
) -> ProductOut:
    '''
        One SKU with its availability.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product to read.

        Returns:
            ProductOut: The product.

        Raises:
            RegisterNotFoundError: No such SKU in this pharmacy.
    '''
    stored = _read_product(db, owner, sku)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
    lots = [lot for lot in read_partition(
                db, LOTS_TABLE, owner,
                bounds = SortBounds(sort_key = 'lot_key', begins_with = f'{sku}#'))
            if lot.get('quantity_remaining', 0) > 0]
    return _product_out(stored, lots)


def _read_product(
    db: Session,
    owner: str,
    sku: str
) -> dict[str, Any] | None:
    '''
        The stored product item, or None.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product to read.

        Returns:
            dict[str, Any] | None: The item as stored.
    '''
    shop = find_shop(db, owner)
    product = find_product(db, shop, sku) if shop else None
    return product_record(product) if product else None


def _product_out(
    stored: dict[str, Any],
    lots: list[dict[str, Any]]
) -> ProductOut:
    '''
        A stored product plus what its lots say about stock and price.

        Args:
            stored (dict[str, Any]): The product item.
            lots (list[dict[str, Any]]): Its lots with units left.

        Returns:
            ProductOut: The product as the API returns it.
    '''
    available = sum(lot['quantity_remaining'] for lot in lots)
    # The price that will actually be charged is the one on the batch that
    # leaves first, which is the one expiring soonest.
    ordered = sorted(lots, key = expiry_order)
    fields = {key: value for key, value in stored.items() if key != OWNER_KEY}
    fields.pop('available_quantity', None)
    fields.pop('ready_to_invoice', None)
    return ProductOut(
        **fields,
        available_quantity = available,
        sale_price = ordered[0]['sale_price'] if ordered else None,
        next_expiry = ordered[0].get('expiry_date') if ordered else None,
        below_minimum = available < stored.get('min_stock', 0),
        # The screen must be able to show what is still un-homologated before
        # the SIN rejects the first invoice, not after.
        ready_to_invoice = all(stored.get(code) for code in
                               ('sin_activity_code', 'sin_product_code', 'sin_unit_code'))
    )


def expiry_order(lot: dict[str, Any]) -> tuple:
    '''
        Sort key for FEFO: soonest expiry first, and a batch with no expiry
        last — not first, because an unknown date must never jump ahead of a
        box that is about to expire.

        Args:
            lot (dict[str, Any]): The lot item.

        Returns:
            tuple: (has no expiry, expiry date, reception time).
    '''
    expiry = lot.get('expiry_date')
    return (expiry is None, expiry or '', lot.get('received_at', ''))


def stored_payments(stored: dict[str, Any]) -> list[dict[str, Any]]:
    '''
        What each means paid of a stored sale. A sale issued before payments
        were combined paid its total one way.

        Args:
            stored (dict[str, Any]): The sale as stored.

        Returns:
            list[dict[str, Any]]: `{method, amount}` per means.
    '''
    return stored.get('payments') or [{'method': stored['payment_method'],
                                       'amount': stored['total']}]


def accepted_notes(stored: dict[str, Any]) -> list[dict[str, Any]]:
    '''
        The Notas de Crédito-Débito of a stored sale that the SIN holds: a
        cancelled one gave everything back.

        Args:
            stored (dict[str, Any]): The sale as stored.

        Returns:
            list[dict[str, Any]]: The accepted notes, as stored.
    '''
    return [note for note in stored.get('credit_notes') or []
            if note['state'] == InvoiceState.ACCEPTED.value]


def buyer_email(stored: dict[str, Any]) -> str | None:
    '''
        Where the buyer of a stored sale receives its documents, if they said.

        Args:
            stored (dict[str, Any]): The sale as stored.

        Returns:
            str | None: The address, or None.
    '''
    return (stored.get('buyer') or {}).get('email')
