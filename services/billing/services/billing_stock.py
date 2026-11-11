'''
    Pharmacy billing: the lots and the rule that decides which units leave.

    A pharmacy does not sell "a box of amoxicillin": it sells the box that
    expires first. So stock is not a number on the product — it is the sum of
    its batches, and a sale walks them in expiry order (FEFO), which is PEPS
    with the clock instead of the calendar of arrival.

    The draw-down is one conditioned UPDATE per batch on what is left of it,
    inside the operation's transaction. Two tills selling the last box at the
    same second is not a rare case at a counter: one of them has to be told
    there is no stock, and it has to be told before the paper prints.
'''
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing_records import LOTS_TABLE, LotItem, OWNER_KEY, LOT_SORT_KEY, lot_key
from schemas.billing import LotOut, LotPricePatch, LotsResponse, BillingError, SaleAllocation
from services.billing import (
    MONEY_DECIMALS,
    SortBounds,
    expiry_order,
    now_iso,
    read_partition,
    write_item
)
from services.billing_store import add_to_lot, get_item


def create_lot(
    db: Session,
    owner: str,
    lot: LotItem
) -> LotOut:
    '''
        Stores one batch as received.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            lot (LotItem): The batch, already priced and costed.

        Returns:
            LotOut: The stored batch.
    '''
    item = dict(lot.__dict__)
    item[OWNER_KEY] = owner
    item[LOT_SORT_KEY] = lot.sort_key
    write_item(db, LOTS_TABLE, item)
    return _lot_out(item)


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
    stored = read_partition(
        db, LOTS_TABLE, owner,
        bounds = SortBounds(sort_key = LOT_SORT_KEY, begins_with = f'{sku}#')
    )
    rows = [row for row in stored
            if not only_available or row.get('quantity_remaining', 0) > 0]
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
    stored = _read_lot(db, owner, sku, lot_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.LOT_NOT_FOUND.value)

    stored['sale_price'] = patch.sale_price
    write_item(db, LOTS_TABLE, stored)
    message = f'Lot {lot_id} of {sku} re-priced to {patch.sale_price} for {owner}.'
    logger.info(message)
    return _lot_out(stored)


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
    consumption: dict[str, list[SaleAllocation]]
) -> None:
    '''
        Takes the allocated units out of their batches, all or nothing.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.

        Raises:
            InvalidInputError: A batch no longer holds the units it was
                promised — another till got there first.
    '''
    _apply(db, owner, consumption, sign = -1)


def give_back(
    db: Session,
    owner: str,
    consumption: dict[str, list[SaleAllocation]]
) -> None:
    '''
        Returns the units of a cancelled note to the batches they left.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.
    '''
    _apply(db, owner, consumption, sign = 1)


def _apply(
    db: Session,
    owner: str,
    consumption: dict[str, list[SaleAllocation]],
    sign: int
) -> None:
    '''
        Moves units in or out of the batches, all inside the caller's
        transaction: if one batch no longer holds its units, the error rolls
        the operation back and none of the others moved either.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            consumption (dict[str, list[SaleAllocation]]): Allocations per SKU.
            sign (int): -1 to sell, +1 to return.

        Raises:
            InvalidInputError: A batch is gone or no longer holds those units.
    '''
    for sku, allocations in consumption.items():
        for allocation in allocations:
            if add_to_lot(db, owner, lot_key(sku, allocation.lot_id),
                          sign * allocation.quantity):
                continue
            error_msg = (f'Stock movement rejected for {owner}: lot '
                         f'{allocation.lot_id} of {sku} cannot move {allocation.quantity}.')
            logger.warning(error_msg)
            raise InvalidInputError(detail = BillingError.INSUFFICIENT_STOCK.value)


def _read_lot(
    db: Session,
    owner: str,
    sku: str,
    lot_id: str
) -> dict[str, Any] | None:
    '''
        One stored batch, or None.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            sku (str): Product the batch belongs to.
            lot_id (str): Batch to read.

        Returns:
            dict[str, Any] | None: The item as stored.
    '''
    return get_item(db, LOTS_TABLE, owner, lot_key(sku, lot_id))


def _lot_out(stored: dict[str, Any]) -> LotOut:
    '''
        A stored batch as the API returns it.

        Args:
            stored (dict[str, Any]): The lot item.

        Returns:
            LotOut: The batch.
    '''
    fields = {key: value for key, value in stored.items()
              if key not in (OWNER_KEY, LOT_SORT_KEY)}
    fields.setdefault('received_at', now_iso())
    return LotOut(**fields)
