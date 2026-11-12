'''
    Purchases on credit: their accounts payable.

    What they protect: a purchase with instalments opens its account, owing
    its total by instalment; a plan that does not add up to the total is
    refused and nothing is received; the accounts read per supplier.
'''
import asyncio
from datetime import timedelta

import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.utils import get_current_time_gmt
from controllers import billing_payables as controllers
from schemas.billing import InstallmentIn, PurchaseLineIn, PurchaseNoteIn
from schemas.billing_cash import AccountStatus
from schemas.billing_payables import PayableError, PayableOut, PayablesResponse
from schemas.billing_receivables import ReceivableError
from services import billing_payables, billing_purchases, billing_stock
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OWNER,
    _database,
    _laboratory,
    _register
)

LINES = [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0, sale_price = 6.0)]


def _plan(*amounts: float) -> list[InstallmentIn]:
    '''Instalments every thirty days.'''
    today = get_current_time_gmt().date()
    return [InstallmentIn(due_date = today + timedelta(days = 30 * (index + 1)), amount = amount)
            for index, amount in enumerate(amounts)]


def _on_credit(
    db,
    plan
):
    '''Ten units at Bs 3 from the laboratory, with the given plan.'''
    _register(db)
    return billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
        supplier_id = _laboratory(db), lines = LINES, installments = plan), CASHIER)


def test_a_purchase_on_credit_opens_its_account(db):
    '''It owes its total, instalment by instalment, to its supplier.'''
    purchase = _on_credit(db, _plan(10.0, 20.0))
    account = billing_payables.get_payable(db, OWNER, purchase.payable_id)
    assert (account.status, account.amount, account.balance) == (AccountStatus.OPEN, 30.0, 30.0)
    assert [part.amount for part in account.installments] == [10.0, 20.0]
    assert billing_payables.list_payables(db, OWNER, _laboratory(db)).balance == 30.0
    with pytest.raises(RegisterNotFoundError) as missing:
        billing_payables.get_payable(db, OWNER, '999')
    assert missing.value.detail == PayableError.PAYABLE_NOT_FOUND.value


def test_a_plan_that_does_not_add_up_receives_nothing(db):
    '''Bs 25 for Bs 30 is refused; the shelf stays empty.'''
    with pytest.raises(InvalidInputError) as refused:
        _on_credit(db, _plan(10.0, 15.0))
    assert refused.value.detail == ReceivableError.INSTALLMENTS_DO_NOT_ADD_UP.value
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 0


def test_the_payable_controllers_return_their_models(db):
    '''Each endpoint returns its model.'''
    purchase = _on_credit(db, _plan(30.0))
    common = {'db': db, 'owner': OWNER, 'request': None, 'current_user': CASHIER}
    listed = asyncio.run(controllers.list_payables_controller(filters = (None, None), **common))
    one = asyncio.run(controllers.get_payable_controller(payable_id = purchase.payable_id,
                                                         **common))
    assert isinstance(listed, PayablesResponse) and isinstance(one, PayableOut)
