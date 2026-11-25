'''
    Pharmacy billing: the inventory by hand — the initial inventory and the
    adjustments, the transfers between branches, and the reading of the
    stock card (kárdex).

    The initial inventory is an adjustment INITIAL_LOAD (step 2 of the shop's
    flow): each line creates a lot, its arrival on the card and its balance.
    Any other adjustment moves units of a lot that exists; a transfer takes
    them out of one branch and puts them in another in the same operation (kept simple on purpose).
'''
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing import Shop
from models.billing_catalog import Product
from models.billing_inventory import InventoryAdjustment, InventoryMovement, Lot, Transfer
from schemas.billing import BillingError
from schemas.billing_inventory import (
    AdjustmentIn,
    AdjustmentLineIn,
    AdjustmentOut,
    AdjustmentReason,
    InventoryError,
    MovementOut,
    MovementQuery,
    MovementType,
    MovementsResponse,
    TransferIn,
    TransferOut
)
from services.billing_catalog import find_product
from services.billing_shop import branch_of, shop_of
from services.billing_stock import StockMove, move_units


def adjust_inventory(
    db: Session,
    owner: str,
    data: AdjustmentIn,
    adjusted_by: str
) -> AdjustmentOut:
    '''
        Records an adjustment and the movements it makes, all or nothing.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            data (AdjustmentIn): The branch, the reason and the lines.
            adjusted_by (str): Who adjusts.

        Returns:
            AdjustmentOut: The adjustment with its movements.

        Raises:
            RegisterNotFoundError: The branch, a product or a lot is not the
                shop's.
            InvalidInputError: A line of the initial inventory without cost,
                price or a positive quantity; another line without its lot or
                with 0 units; or more units taken than the branch holds.
    '''
    shop = shop_of(db, owner)
    branch = branch_of(shop, data.branch_id)
    adjustment = InventoryAdjustment(branch_id = branch.id, reason = data.reason,
                                     note = data.note, created_by = adjusted_by)
    db.add(adjustment)
    db.flush()
    initial = data.reason == AdjustmentReason.INITIAL_LOAD
    move = StockMove(MovementType.INITIAL if initial else MovementType.ADJUSTMENT, adjusted_by)
    for line in data.lines:
        lot_id = (_new_lot(db, shop, line) if initial
                  else _existing_lot(db, shop, line))
        movement = move_units(db, branch, lot_id, line.quantity, move)
        movement.adjustment_id = adjustment.id
    db.flush()
    message = (f'Inventory of {owner} adjusted in branch {branch.sin_code} by {adjusted_by}: '
               f'{data.reason.value}, {len(data.lines)} line(s).')
    logger.info(message)
    return AdjustmentOut(id = adjustment.id, branch_id = branch.id, reason = adjustment.reason,
                         note = adjustment.note, created_by = adjusted_by,
                         created_at = adjustment.created_at,
                         movements = _movements_out(db, adjustment.movements))


def transfer_stock(
    db: Session,
    owner: str,
    data: TransferIn,
    transferred_by: str
) -> TransferOut:
    '''
        Sends units of lots from one branch of the shop to another.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            data (TransferIn): The two branches and the lines.
            transferred_by (str): Who sends them.

        Returns:
            TransferOut: The transfer with its movements out and in.

        Raises:
            RegisterNotFoundError: A branch or a lot is not the shop's.
            InvalidInputError: The same branch twice, or more units than the
                branch sending them holds.
    '''
    if data.from_branch_id == data.to_branch_id:
        raise InvalidInputError(detail = InventoryError.TRANSFER_SAME_BRANCH.value)
    shop = shop_of(db, owner)
    source, target = branch_of(shop, data.from_branch_id), branch_of(shop, data.to_branch_id)
    transfer = Transfer(from_branch_id = source.id, to_branch_id = target.id, note = data.note,
                        created_by = transferred_by)
    db.add(transfer)
    db.flush()
    for line in data.lines:
        lot_id = _lot_id_of(db, shop, line.lot_id)
        for branch, units, kind in ((source, -line.quantity, MovementType.TRANSFER_OUT),
                                    (target, line.quantity, MovementType.TRANSFER_IN)):
            movement = move_units(db, branch, lot_id, units, StockMove(kind, transferred_by))
            movement.transfer_id = transfer.id
    db.flush()
    message = (f'{transferred_by} sent {len(data.lines)} line(s) from branch {source.sin_code} '
               f'to {target.sin_code} for {owner}.')
    logger.info(message)
    return TransferOut(id = transfer.id, from_branch_id = source.id, to_branch_id = target.id,
                       note = transfer.note, created_by = transferred_by,
                       created_at = transfer.created_at,
                       movements = _movements_out(db, transfer.movements))


def list_movements(
    db: Session,
    owner: str,
    query: MovementQuery
) -> MovementsResponse:
    '''
        The shop's stock card, oldest first, by product, branch and days.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            query (MovementQuery): What to narrow it to.

        Returns:
            MovementsResponse: The entries.
    '''
    shop = shop_of(db, owner)
    statement = (select(InventoryMovement).join(Lot).join(Product)
                 .where(Product.shop_id == shop.id).order_by(InventoryMovement.id))
    if query.sku:
        statement = statement.where(Product.sku == query.sku)
    if query.branch_id:
        statement = statement.where(InventoryMovement.branch_id == query.branch_id)
    if query.date_from:
        statement = statement.where(InventoryMovement.created_at
                                    >= datetime.combine(query.date_from, time.min))
    if query.date_to:
        statement = statement.where(InventoryMovement.created_at
                                    <= datetime.combine(query.date_to, time.max))
    items = _movements_out(db, list(db.execute(statement).scalars()))
    return MovementsResponse(items = items, total = len(items))


def _new_lot(
    db: Session,
    shop: Shop,
    line: AdjustmentLineIn
) -> int:
    '''
        The lot a line of the initial inventory brings.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            line (AdjustmentLineIn): The line.

        Returns:
            int: The new lot.

        Raises:
            InvalidInputError: INITIAL_LINE_INCOMPLETE.
    '''
    if line.unit_cost is None or line.sale_price is None or line.quantity <= 0:
        raise InvalidInputError(detail = InventoryError.INITIAL_LINE_INCOMPLETE.value)
    product = find_product(db, shop, line.sku)
    if product is None:
        raise RegisterNotFoundError(detail = BillingError.PRODUCT_NOT_FOUND.value)
    lot = Lot(product = product, unit_cost = line.unit_cost, sale_price = line.sale_price,
              lot_code = line.lot_code, expiry_date = line.expiry_date)
    db.add(lot)
    db.flush()
    return lot.id


def _existing_lot(
    db: Session,
    shop: Shop,
    line: AdjustmentLineIn
) -> int:
    '''
        The lot an adjustment line moves.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            line (AdjustmentLineIn): The line.

        Returns:
            int: The lot.

        Raises:
            InvalidInputError: ADJUSTMENT_LINE_WITHOUT_LOT, or 0 units.
    '''
    if line.lot_id is None or line.quantity == 0:
        raise InvalidInputError(detail = InventoryError.ADJUSTMENT_LINE_WITHOUT_LOT.value)
    return _lot_id_of(db, shop, line.lot_id, line.sku)


def _lot_id_of(
    db: Session,
    shop: Shop,
    lot_id: int,
    sku: str | None = None
) -> int:
    '''
        A lot of the shop (of that product, when given), or LOT_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            lot_id (int): The lot.
            sku (str | None): Its product, when the line names it.

        Returns:
            int: The lot.
    '''
    statement = select(Lot.id).join(Product).where(Product.shop_id == shop.id, Lot.id == lot_id)
    if sku:
        statement = statement.where(Product.sku == sku)
    if db.execute(statement).first() is None:
        raise RegisterNotFoundError(detail = BillingError.LOT_NOT_FOUND.value)
    return lot_id


def _movements_out(
    db: Session,
    movements: list[InventoryMovement]
) -> list[MovementOut]:
    '''
        Entries of the stock card as the API returns them, with their SKU and lot code.

        Args:
            db (Session): The database session.
            movements (list[InventoryMovement]): The entries.

        Returns:
            list[MovementOut]: The entries.
    '''
    lots = {lot_id: (sku, lot_code) for lot_id, sku, lot_code in db.execute(
        select(Lot.id, Product.sku, Lot.lot_code).join(Product).where(
            Lot.id.in_([movement.lot_id for movement in movements]))).all()} if movements else {}
    return [MovementOut(id = movement.id, branch_id = movement.branch_id,
                        lot_id = movement.lot_id, sku = lots[movement.lot_id][0],
                        lot_code = lots[movement.lot_id][1],
                        movement_type = movement.movement_type, quantity = movement.quantity,
                        adjustment_id = movement.adjustment_id,
                        transfer_id = movement.transfer_id, created_by = movement.created_by,
                        created_at = movement.created_at)
            for movement in movements]
