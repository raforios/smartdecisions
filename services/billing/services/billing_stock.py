'''
    Pharmacy billing: the lots, their stock in each branch, and the stock
    card (kárdex) that records every unit entering or leaving.

    A pharmacy does not sell "a box of amoxicillin": it sells the box that
    expires first. So stock is not a number on the product — it is the sum of
    its batches, and a sale walks them in expiry order (FEFO), which is PEPS
    with the clock instead of the calendar of arrival.

    Every movement of a lot in a branch is a row of the stock card, and its
    balance (`Stock`) changes in the same transaction, with one UPDATE
    conditioned on what is left: two tills selling the last box at the same
    second is not a rare case at a counter, and one of them has to be told
    there is no stock before the paper prints.

    The services that have not moved to the relational model yet work on the
    branch the shop sells from (`working_point`) and read lots as records.
'''
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Branch, Shop
from models.billing_catalog import Product
from models.billing_inventory import InventoryMovement, Lot, Stock
from models.billing_records import LotItem
from schemas.billing import (
    BillingError,
    LotOut,
    LotPricePatch,
    LotsResponse,
    ProductOut,
    ProductsResponse,
    SaleAllocation
)
from schemas.billing_inventory import MovementType
from services.billing import MONEY_DECIMALS, expiry_order, products_by_sku, read_product
from services.billing_catalog import find_product
from services.billing_shop import find_shop, shop_of, working_point

# The movements a lot enters the shop with.
ARRIVALS = (MovementType.INITIAL, MovementType.PURCHASE)


@dataclass(frozen = True)
class StockMove:
    '''
        Why units move and who moved them: what the stock card records.
    '''
    movement_type: MovementType
    moved_by: str | None = None


def shop_lots(
    db: Session,
    owner: str
) -> list[dict[str, Any]]:
    '''
        Every lot of the shop with what is left of it in the branch it sells
        from, as the services read lots.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.

        Returns:
            list[dict[str, Any]]: One record per lot.
    '''
    shop = find_shop(db, owner)
    if shop is None:
        return []
    branch, _point = working_point(shop)
    received = (select(InventoryMovement.lot_id,
                       func.sum(InventoryMovement.quantity).label('received'))
                .where(InventoryMovement.movement_type.in_(ARRIVALS))
                .group_by(InventoryMovement.lot_id).subquery())
    rows = db.execute(
        select(Lot, Product.sku, Stock.quantity, received.c.received)
        .join(Product, Lot.product_id == Product.id)
        .outerjoin(Stock, and_(Stock.lot_id == Lot.id, Stock.branch_id == branch.id))
        .outerjoin(received, received.c.lot_id == Lot.id)
        .where(Product.shop_id == shop.id)
    ).all()
    return [_lot_record(lot, sku, left or 0, arrived or 0) for lot, sku, left, arrived in rows]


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
    lots = shop_lots(db, owner)

    by_sku: dict[str, list[dict[str, Any]]] = {}
    for lot in lots:
        if lot.get('quantity_remaining', 0) > 0:
            by_sku.setdefault(lot['sku'], []).append(lot)

    items: list[ProductOut] = []
    for stored in sorted(products, key = lambda row: row['sku']):
        if only_active and not stored.get('is_active', True):
            continue
        items.append(_product_out(stored, by_sku.get(stored['sku'], [])))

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
    stored = read_product(db, owner, sku)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
    lots = [lot for lot in shop_lots(db, owner)
            if lot['sku'] == sku and lot['quantity_remaining'] > 0]
    return _product_out(stored, lots)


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
    fields = dict(stored)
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


def create_lot(
    db: Session,
    owner: str,
    lot: LotItem,
    received_by: str | None = None
) -> LotOut:
    '''
        Stores one batch as received in the branch the shop sells from: the
        lot, its arrival on the stock card and its balance.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            lot (LotItem): The batch, already priced and costed.
            received_by (str | None): Who received it.

        Returns:
            LotOut: The stored batch, with the id the database gave it.

        Raises:
            RegisterNotFoundError: The SKU is not in the catalogue.
    '''
    shop = shop_of(db, owner)
    product = find_product(db, shop, lot.sku)
    if product is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
    branch, _point = working_point(shop)
    stored = Lot(product = product, lot_code = lot.lot_code,
                 expiry_date = date.fromisoformat(lot.expiry_date) if lot.expiry_date else None,
                 unit_cost = lot.unit_cost, sale_price = lot.sale_price,
                 purchase_id = int(lot.purchase_id) if lot.purchase_id else None,
                 purchase_order_line_id = lot.purchase_order_line_id)
    db.add(stored)
    db.flush()
    arrival = MovementType.PURCHASE if lot.purchase_id else MovementType.INITIAL
    move_units(db, branch, stored.id, lot.quantity_received, StockMove(arrival, received_by))
    return _lot_out(_lot_record(stored, product.sku, lot.quantity_received,
                                lot.quantity_received))


def lots_of(
    db: Session,
    owner: str,
    sku: str,
    only_available: bool = True
) -> LotsResponse:
    '''
        The batches of one SKU, in the order they will be sold.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product to read.
            only_available (bool): Leave out exhausted batches.

        Returns:
            LotsResponse: Batches and the units they add up to.
    '''
    rows = [row for row in shop_lots(db, owner) if row['sku'] == sku
            and (not only_available or row['quantity_remaining'] > 0)]
    rows.sort(key = expiry_order)
    return LotsResponse(
        sku = sku,
        items = [_lot_out(row) for row in rows],
        available_quantity = sum(row['quantity_remaining'] for row in rows)
    )


def reprice_lot(
    db: Session,
    owner: str,
    sku: str,
    lot_id: str,
    patch: LotPricePatch
) -> LotOut:
    '''
        Changes the shelf price of one batch.

        The cost is not touched: it is what the pharmacy paid, and rewriting it
        would rewrite the margin of every sale already made from the batch.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product the batch belongs to.
            lot_id (str): Batch to re-price.
            patch (LotPricePatch): The new price.

        Returns:
            LotOut: The batch after the change.

        Raises:
            RegisterNotFoundError: No such batch in this pharmacy.
    '''
    lot = _lot_of(db, shop_of(db, owner), sku, lot_id)
    lot.sale_price = patch.sale_price
    db.flush()
    message = f'Lot {lot_id} of {sku} re-priced to {patch.sale_price} for {owner}.'
    logger.info(message)
    return next(_lot_out(row) for row in shop_lots(db, owner) if row['lot_id'] == lot_id)


def allocate(
    lots: list[dict[str, Any]],
    quantity: float
) -> list[SaleAllocation]:
    '''
        Which batches cover a quantity, soonest expiry first.

        Args:
            lots (list[dict[str, Any]]): Batches of one SKU with units left.
            quantity (float): Units being sold.

        Returns:
            list[SaleAllocation]: Units taken from each batch.

        Raises:
            InvalidInputError: The batches do not cover the quantity.
    '''
    pending = quantity
    taken: list[SaleAllocation] = []
    for lot in sorted(lots, key = expiry_order):
        if pending <= 0:
            break
        available = lot.get('quantity_remaining', 0)
        if available <= 0:
            continue
        units = min(pending, available)
        taken.append(SaleAllocation(
            lot_id = lot['lot_id'], lot_code = lot.get('lot_code'),
            expiry_date = lot.get('expiry_date'), quantity = units,
            unit_price = lot['sale_price'], unit_cost = lot['unit_cost'],
            amount = round(units * lot['sale_price'], MONEY_DECIMALS)
        ))
        pending -= units

    if pending > 0:
        raise InvalidInputError(detail = BillingError.INSUFFICIENT_STOCK.value)
    return taken


def draw_down(
    db: Session,
    owner: str,
    consumption: dict[str, list[SaleAllocation]],
    move: StockMove
) -> list[InventoryMovement]:
    '''
        Takes the allocated units out of their batches, all or nothing: if
        one batch no longer holds its units, the error rolls the operation
        back and none of the others moved either.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.
            move (StockMove): Why they leave and who moves them.

        Returns:
            list[InventoryMovement]: One movement per allocation, in order.

        Raises:
            InvalidInputError: A batch no longer holds the units it was
                promised — another till got there first.
    '''
    return _apply(db, owner, consumption, move, sign = -1)


def give_back(
    db: Session,
    owner: str,
    consumption: dict[str, list[SaleAllocation]],
    move: StockMove
) -> list[InventoryMovement]:
    '''
        Returns units to the batches they left.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.
            move (StockMove): Why they come back and who moves them.

        Returns:
            list[InventoryMovement]: One movement per allocation, in order.
    '''
    return _apply(db, owner, consumption, move, sign = 1)


def _apply(
    db: Session,
    owner: str,
    consumption: dict[str, list[SaleAllocation]],
    move: StockMove,
    sign: int
) -> list[InventoryMovement]:
    '''
        Moves the units of every allocation in the branch the shop sells
        from, inside the caller's transaction.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.
            move (StockMove): Why and who.
            sign (int): -1 to take, +1 to return.

        Returns:
            list[InventoryMovement]: One movement per allocation, in order.
    '''
    branch, _point = working_point(shop_of(db, owner))
    return [move_units(db, branch, int(allocation.lot_id), sign * allocation.quantity, move)
            for allocations in consumption.values() for allocation in allocations]


def move_units(
    db: Session,
    branch: Branch,
    lot_id: int,
    units: float,
    move: StockMove
) -> InventoryMovement:
    '''
        One movement of a lot in a branch and its balance, together: units
        entering (+) or leaving (-), never more than the branch holds.

        Args:
            db (Session): The database session.
            branch (Branch): Where the units move.
            lot_id (int): The lot.
            units (float): Units to add, negative to take.
            move (StockMove): Why and who.

        Returns:
            InventoryMovement: The row of the stock card.

        Raises:
            InvalidInputError: INSUFFICIENT_STOCK when the branch does not
                hold what is taken.
    '''
    statement = (update(Stock).where(Stock.branch_id == branch.id, Stock.lot_id == lot_id)
                 .values(quantity = Stock.quantity + units, updated_at = get_current_time_gmt()))
    if units < 0:
        statement = statement.where(Stock.quantity >= -units)
    if db.execute(statement).rowcount != 1:
        if units < 0:
            error_msg = (f'Stock movement rejected in branch {branch.id}: lot {lot_id} '
                         f'cannot give {-units}.')
            logger.warning(error_msg)
            raise InvalidInputError(detail = BillingError.INSUFFICIENT_STOCK.value)
        db.add(Stock(branch_id = branch.id, lot_id = lot_id, quantity = units,
                     updated_at = get_current_time_gmt()))
    movement = InventoryMovement(branch_id = branch.id, lot_id = lot_id, quantity = units,
                                 movement_type = move.movement_type, created_by = move.moved_by)
    db.add(movement)
    db.flush()
    return movement


def _lot_of(
    db: Session,
    shop: Shop,
    sku: str,
    lot_id: str
) -> Lot:
    '''
        One lot of a product of the shop, or LOT_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            sku (str): The product.
            lot_id (str): The lot, as the API names it.

        Returns:
            Lot: The lot.
    '''
    lot = db.execute(select(Lot).join(Product).where(
        Product.shop_id == shop.id, Product.sku == sku,
        Lot.id == (int(lot_id) if lot_id.isdigit() else -1))).scalar_one_or_none()
    if lot is None:
        raise RegisterNotFoundError(detail = BillingError.LOT_NOT_FOUND.value)
    return lot


def _lot_record(
    lot: Lot,
    sku: str,
    remaining: float,
    received: float
) -> dict[str, Any]:
    '''
        A lot as the services read it.

        Args:
            lot (Lot): The lot.
            sku (str): Its product.
            remaining (float): What is left in the branch.
            received (float): What arrived.

        Returns:
            dict[str, Any]: The record.
    '''
    return {'lot_id': str(lot.id), 'sku': sku, 'lot_code': lot.lot_code,
            'expiry_date': lot.expiry_date.isoformat() if lot.expiry_date else None,
            'unit_cost': lot.unit_cost, 'sale_price': lot.sale_price,
            'quantity_received': received, 'quantity_remaining': remaining,
            'received_at': lot.created_at.isoformat(timespec = 'seconds')}


def _lot_out(stored: dict[str, Any]) -> LotOut:
    '''
        A stored batch as the API returns it.

        Args:
            stored (dict[str, Any]): The lot record.

        Returns:
            LotOut: The batch.
    '''
    return LotOut(**stored)
