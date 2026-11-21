'''
    The shop, how it invoices, and its branches and points of sale: a shop is
    created with its head office and point of sale 0, its numbering survives
    a rename, returns and exchanges take one of the windows BearSoft offers,
    and one shop never reaches another's branches.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.billing_shop import (
    BranchEdit,
    BranchIn,
    InvoiceSettingsIn,
    PointOfSaleEdit,
    PointOfSaleNew,
    ShopError,
    ShopIn
)
from services import billing_shop
from tests.test_billing import OTHER_OWNER, OWNER, _database # pylint: disable=unused-import

NEW_OWNER = 'nueva.farmacia@bearsoft.com.bo'
MANAGER = 'gerente@farmacia.bo'


def test_a_new_shop_can_sell_from_its_head_office(db):
    '''Created with branch 0, its point of sale 0 and invoicing switched off.'''
    shop = billing_shop.save_shop(db, NEW_OWNER, ShopIn(trade_name = 'Nueva'), MANAGER)
    branches = billing_shop.list_branches(db, NEW_OWNER)
    assert (shop.next_sale_number, branches.total) == (1, 1)
    assert [point.sin_code for point in branches.items[0].points_of_sale] == [0]
    assert not billing_shop.get_invoice_settings(db, NEW_OWNER).invoicing_enabled
    branch, point = billing_shop.working_point(billing_shop.shop_of(db, NEW_OWNER))
    assert (branch.sin_code, point.sin_code) == (0, 0)


def test_saving_the_shop_again_changes_it_and_keeps_its_numbering(db):
    '''Renaming a shop must not restart its numbering.'''
    billing_shop.shop_of(db, OWNER).last_sale_number = 41
    saved = billing_shop.save_shop(db, OWNER, ShopIn(trade_name = 'Central'), MANAGER)
    assert (saved.trade_name, saved.next_sale_number) == ('Central', 42)
    assert billing_shop.get_shop(db, OWNER).updated_at is not None


@pytest.mark.parametrize(('returns', 'exchanges', 'hours'), [
    (True, False, None), (False, True, 36)
])
def test_returns_and_exchanges_take_an_offered_window(
    db,
    returns,
    exchanges,
    hours
):
    '''Either on without 24 or 48 hours is refused; with 48 both are kept.'''
    with pytest.raises(InvalidInputError) as refused:
        billing_shop.save_shop(db, OWNER, ShopIn(
            trade_name = 'Central', returns_enabled = returns, exchanges_enabled = exchanges,
            return_window_hours = hours), MANAGER)
    assert refused.value.detail == ShopError.RETURN_WINDOW_INVALID.value
    saved = billing_shop.save_shop(db, OWNER, ShopIn(
        trade_name = 'Central', returns_enabled = returns, exchanges_enabled = exchanges,
        return_window_hours = 48), MANAGER)
    assert (saved.returns_enabled, saved.exchanges_enabled, saved.return_window_hours) == (
        returns, exchanges, 48)


def test_a_shop_not_set_up_answers_with_its_code(db):
    '''Nothing is created by reading.'''
    with pytest.raises(RegisterNotFoundError) as missing:
        billing_shop.get_shop(db, NEW_OWNER)
    assert missing.value.detail == ShopError.SHOP_NOT_FOUND.value
    assert billing_shop.find_shop(db, NEW_OWNER) is None


def test_the_invoicing_settings_are_saved_with_who_saved_them(db):
    '''How the shop invoices, and by whom it was last changed.'''
    saved = billing_shop.save_invoice_settings(db, OWNER, InvoiceSettingsIn(
        invoicing_enabled = True, nit = '1234567', business_name = 'Farmacia Demo SRL'), MANAGER)
    assert (saved.invoicing_enabled, saved.updated_by) == (True, MANAGER)


def test_a_branch_is_added_once_with_its_point_of_sale(db):
    '''A second branch with the same SIN number is refused.'''
    branch = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 1, name = 'Norte'))
    assert [point.sin_code for point in branch.points_of_sale] == [0]
    with pytest.raises(RegisterAlreadyExistsError) as repeated:
        billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 1, name = 'Otra'))
    assert repeated.value.detail == ShopError.BRANCH_ALREADY_EXISTS.value


def test_a_branch_changes_but_not_its_number(db):
    '''Only what was sent changes.'''
    branch = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 2, name = 'Sur',
                                                            phone = '111'))
    changed = billing_shop.update_branch(db, OWNER, BranchEdit(branch_id = branch.id,
                                                               name = 'Sur 2'))
    assert (changed.sin_code, changed.name, changed.phone) == (2, 'Sur 2', '111')


def test_another_shop_does_not_reach_a_branch_or_a_point_of_sale(db):
    '''A branch of another shop answers like one that does not exist.'''
    billing_shop.save_shop(db, OTHER_OWNER, ShopIn(trade_name = 'Otra'), MANAGER)
    mine = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 3, name = 'Este'))
    with pytest.raises(RegisterNotFoundError) as foreign:
        billing_shop.update_branch(db, OTHER_OWNER, BranchEdit(branch_id = mine.id, name = 'x'))
    assert foreign.value.detail == ShopError.BRANCH_NOT_FOUND.value
    with pytest.raises(RegisterNotFoundError) as foreign_point:
        billing_shop.update_point_of_sale(db, OTHER_OWNER, PointOfSaleEdit(
            point_id = mine.points_of_sale[0].id, is_active = False))
    assert foreign_point.value.detail == ShopError.POINT_OF_SALE_NOT_FOUND.value


def test_a_point_of_sale_is_added_once_and_put_out_of_use(db):
    '''The SIN number is not repeated within a branch.'''
    branch = billing_shop.create_branch(db, OWNER, BranchIn(sin_code = 4, name = 'Oeste'))
    point = billing_shop.create_point_of_sale(db, OWNER, PointOfSaleNew(branch_id = branch.id,
                                                                        sin_code = 1))
    with pytest.raises(RegisterAlreadyExistsError):
        billing_shop.create_point_of_sale(db, OWNER, PointOfSaleNew(branch_id = branch.id,
                                                                    sin_code = 1))
    stopped = billing_shop.update_point_of_sale(db, OWNER, PointOfSaleEdit(point_id = point.id,
                                                                           is_active = False))
    assert not stopped.is_active


def test_without_an_active_point_of_sale_there_is_nowhere_to_sell(db):
    '''Every point out of use: the shop is told, never a guess.'''
    shop = billing_shop.shop_of(db, OWNER)
    for branch in shop.branches:
        for point in branch.points_of_sale:
            point.is_active = False
    with pytest.raises(RegisterNotFoundError) as nowhere:
        billing_shop.working_point(shop)
    assert nowhere.value.detail == ShopError.POINT_OF_SALE_NOT_FOUND.value
