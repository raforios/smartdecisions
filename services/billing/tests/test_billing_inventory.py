'''
    The inventory on the stock card: the initial inventory creates lots and
    their balance, every sale and its cancellation leave their movement, an
    adjustment never takes what a branch does not hold, a faulty product is
    exchanged with an adjustment and nothing else, and a transfer moves units
    between branches at once.
'''
import pytest

from core.exceptions import InvalidInputError
from schemas.billing import BillingError, PurchaseLineIn, SaleLineIn
from schemas.billing_inventory import (
    AdjustmentIn,
    AdjustmentLineIn,
    AdjustmentReason,
    InventoryError,
    MovementQuery,
    MovementType,
    TransferIn,
    TransferLineIn
)
from schemas.billing_shop import BranchIn
from services import billing_inventory, billing_sales, billing_shop, billing_stock
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _receive,
    _register,
    _sell
)

MANAGER = 'gerente@farmacia.bo'


def _head_office(db) -> int:
    '''The branch the demo shop sells from.'''
    return billing_shop.working_point(billing_shop.shop_of(db, OWNER))[0].id


def _initial(
    db,
    quantity: float = 10
):
    '''Loads PARA500 into the head office as initial inventory.'''
    return billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
        branch_id = _head_office(db), reason = AdjustmentReason.INITIAL_LOAD,
        lines = [AdjustmentLineIn(sku = 'PARA500', quantity = quantity, unit_cost = 3.0,
                                  sale_price = 6.0, expiry_date = LATER)]), MANAGER)


def test_the_initial_inventory_creates_lots_that_can_be_sold(db):
    '''Its lot, its INITIAL movement and its balance: then it sells.'''
    _register(db)
    adjustment = _initial(db)
    assert [move.movement_type for move in adjustment.movements] == [MovementType.INITIAL]
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 10
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 4)])
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 6


def test_a_line_of_the_initial_inventory_needs_cost_and_price(db):
    '''A lot without its cost or price cannot be valued.'''
    _register(db)
    with pytest.raises(InvalidInputError) as incomplete:
        billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
            branch_id = _head_office(db), reason = AdjustmentReason.INITIAL_LOAD,
            lines = [AdjustmentLineIn(sku = 'PARA500', quantity = 5)]), MANAGER)
    assert incomplete.value.detail == InventoryError.INITIAL_LINE_INCOMPLETE.value


def test_an_adjustment_moves_an_existing_lot_and_never_below_zero(db):
    '''A count takes units out of a lot; taking more than is left is refused.'''
    _register(db)
    lot_id = _initial(db).movements[0].lot_id
    branch_id = _head_office(db)
    billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
        branch_id = branch_id, reason = AdjustmentReason.DAMAGE,
        lines = [AdjustmentLineIn(sku = 'PARA500', lot_id = lot_id, quantity = -3)]), MANAGER)
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 7
    with pytest.raises(InvalidInputError) as short:
        billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
            branch_id = branch_id, reason = AdjustmentReason.COUNT,
            lines = [AdjustmentLineIn(sku = 'PARA500', lot_id = lot_id, quantity = -8)]),
            MANAGER)
    assert short.value.detail == BillingError.INSUFFICIENT_STOCK.value
    with pytest.raises(InvalidInputError) as without_lot:
        billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
            branch_id = branch_id, reason = AdjustmentReason.COUNT,
            lines = [AdjustmentLineIn(sku = 'PARA500', quantity = 1)]), MANAGER)
    assert without_lot.value.detail == InventoryError.ADJUSTMENT_LINE_WITHOUT_LOT.value


def test_a_faulty_product_is_exchanged_with_an_adjustment(db):
    '''The faulty unit comes back and is written off, the new one leaves: one unit less.'''
    _register(db)
    lot_id = _initial(db).movements[0].lot_id
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)])
    exchange = billing_inventory.adjust_inventory(db, OWNER, AdjustmentIn(
        branch_id = _head_office(db), reason = AdjustmentReason.DEFECT,
        note = 'Blíster roto', lines = [
            AdjustmentLineIn(sku = 'PARA500', lot_id = lot_id, quantity = 1),
            AdjustmentLineIn(sku = 'PARA500', lot_id = lot_id, quantity = -1),
            AdjustmentLineIn(sku = 'PARA500', lot_id = lot_id, quantity = -1)]), MANAGER)
    assert (exchange.reason, len(exchange.movements)) == (AdjustmentReason.DEFECT, 3)
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 8


def test_a_transfer_moves_units_from_one_branch_to_another(db):
    '''Out of the head office and into the other branch, in one operation.'''
    _register(db)
    lot_id = _initial(db).movements[0].lot_id
    north = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 1, name = 'Norte'))
    transfer = billing_inventory.transfer_stock(db, OWNER, TransferIn(
        from_branch_id = _head_office(db), to_branch_id = north.id,
        lines = [TransferLineIn(lot_id = lot_id, quantity = 4)]), MANAGER)
    assert [(move.movement_type, move.quantity) for move in transfer.movements] == [
        (MovementType.TRANSFER_OUT, -4), (MovementType.TRANSFER_IN, 4)]
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 6
    with pytest.raises(InvalidInputError) as same:
        billing_inventory.transfer_stock(db, OWNER, TransferIn(
            from_branch_id = north.id, to_branch_id = north.id,
            lines = [TransferLineIn(lot_id = lot_id, quantity = 1)]), MANAGER)
    assert same.value.detail == InventoryError.TRANSFER_SAME_BRANCH.value


def test_the_stock_card_records_a_purchase_a_sale_and_its_cancellation(db):
    '''Every unit that moves is on the card, with who moved it and the lot's code.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                 sale_price = 6.0, expiry_date = LATER, lot_code = 'L-2611')])
    sale = _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    billing_sales.cancel_sale(db, OWNER, sale.sale_id, CASHIER)
    card = billing_inventory.list_movements(db, OWNER, MovementQuery(sku = 'PARA500'))
    assert [(move.movement_type, move.quantity) for move in card.items] == [
        (MovementType.PURCHASE, 10), (MovementType.SALE, -2), (MovementType.SALE_REVERSAL, 2)]
    assert card.items[1].created_by == CASHIER
    assert {move.lot_code for move in card.items} == {'L-2611'}
    assert not billing_inventory.list_movements(db, OWNER, MovementQuery(sku = 'NONE')).items


def test_the_lots_read_the_balance_of_the_branch_the_shop_sells_from(db):
    '''What another branch holds is not on the counter's shelf.'''
    _register(db)
    lot_id = _initial(db).movements[0].lot_id
    north = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 2, name = 'Sur'))
    billing_stock.move_units(db, billing_shop.branch_of(billing_shop.shop_of(db, OWNER),
                                                       north.id),
                             lot_id, 5, billing_stock.StockMove(MovementType.ADJUSTMENT))
    lots = billing_stock.shop_lots(db, OWNER)
    assert [(lot['quantity_received'], lot['quantity_remaining']) for lot in lots] == [(10, 10)]
