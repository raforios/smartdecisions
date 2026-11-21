'''
    Purchases on credit: their accounts payable.

    What they protect: a purchase with instalments opens its account, owing
    its total by instalment; a plan that does not add up to the total is
    refused and nothing is received; the accounts read per supplier; each
    payment is an expense, the account is PAID once nothing is owed and a
    cancelled payment opens it again.
'''
import asyncio
from datetime import timedelta

import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.utils import get_current_time_gmt
from controllers import billing_payables as controllers
from schemas.billing import InstallmentIn, PaymentMethod, PurchaseLineIn, PurchaseNoteIn
from schemas.billing import BillingError
from schemas.billing_cash import AccountStatus, MovementStatus
from schemas.billing_payables import (
    PayableError,
    PayableOut,
    PayablePaymentIn,
    PayablesResponse
)
from schemas.billing_receivables import ReceivableError
from services import billing_expenses, billing_payables, billing_purchases, billing_stock
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OWNER,
    _database,
    _laboratory,
    _register,
    _supplier_payment
)
from tests.test_controllers import _audited # pylint: disable=unused-import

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
        supplier_id = _laboratory(db), payment_method = PaymentMethod.CREDIT, lines = LINES,
        installments = plan), CASHIER)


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


def _pay(
    db,
    payable_id: str,
    number: int,
    amount: float,
    method: PaymentMethod = PaymentMethod.BANK_TRANSFER
) -> PayableOut:
    '''Pays part of an instalment as the cashier.'''
    return billing_payables.pay_installment(db, OWNER, payable_id, PayablePaymentIn(
        installment_number = number, amount = amount, category_id = _supplier_payment(db),
        payment_method = method), CASHIER)


def test_paying_every_instalment_settles_the_account(db):
    '''Part of the first, the rest of it, the second: PAID, each payment on record.'''
    payable_id = _on_credit(db, _plan(10.0, 20.0)).payable_id

    partial = _pay(db, payable_id, 1, 4.0)
    assert (partial.status, partial.balance, partial.installments[0].balance) == (
        AccountStatus.OPEN, 26.0, 6.0)
    _pay(db, payable_id, 1, 6.0)
    settled = _pay(db, payable_id, 2, 20.0)

    assert (settled.status, settled.balance) == (AccountStatus.PAID, 0.0)
    assert [payment.amount for payment in settled.installments[0].payments] == [4.0, 6.0]
    assert settled.installments[1].payments[0].installment_number == 2


def test_a_cancelled_payment_opens_the_account_again(db):
    '''What it paid is owed again.'''
    payable_id = _on_credit(db, _plan(30.0)).payable_id
    paid = _pay(db, payable_id, 1, 30.0)
    expense_id = paid.installments[0].payments[0].expense_id

    billing_expenses.cancel_expense(db, OWNER, Viewer(CASHIER, False), expense_id)
    account = billing_payables.get_payable(db, OWNER, payable_id)

    assert (account.status, account.balance) == (AccountStatus.OPEN, 30.0)
    assert account.installments[0].payments[0].status is MovementStatus.CANCELLED


def test_a_payment_is_refused_beyond_what_is_owed_or_out_of_the_plan(db):
    '''More than the instalment owes, a number it does not have, a settled account.'''
    payable_id = _on_credit(db, _plan(30.0)).payable_id

    with pytest.raises(InvalidInputError) as beyond:
        _pay(db, payable_id, 1, 30.01)
    assert beyond.value.detail == PayableError.PAYMENT_EXCEEDS_BALANCE.value
    with pytest.raises(RegisterNotFoundError) as missing:
        _pay(db, payable_id, 2, 1.0)
    assert missing.value.detail == PayableError.INSTALLMENT_NOT_FOUND.value
    _pay(db, payable_id, 1, 30.0)
    with pytest.raises(InvalidInputError) as settled:
        _pay(db, payable_id, 1, 1.0)
    assert settled.value.detail == PayableError.PAYABLE_NOT_OPEN.value


def test_a_payment_in_cash_needs_the_cash_in_the_till(db):
    '''The cashier's till opened at zero: nothing is paid out of it.'''
    payable_id = _on_credit(db, _plan(30.0)).payable_id
    with pytest.raises(InvalidInputError) as refused:
        _pay(db, payable_id, 1, 10.0, PaymentMethod.CASH)
    assert refused.value.detail == BillingError.EXPENSE_EXCEEDS_CASH.value


def test_the_payable_controllers_return_their_models(
    db,
    audited
):
    '''Each endpoint returns its model; paying is audited.'''
    purchase = _on_credit(db, _plan(30.0))
    common = {'db': db, 'owner': OWNER, 'request': None, 'current_user': CASHIER}
    listed = asyncio.run(controllers.list_payables_controller(filters = (None, None), **common))
    one = asyncio.run(controllers.get_payable_controller(payable_id = purchase.payable_id,
                                                         **common))
    paid = asyncio.run(controllers.pay_installment_controller(
        target = (purchase.payable_id, PayablePaymentIn(
            installment_number = 1, amount = 30.0, category_id = _supplier_payment(db),
            payment_method = PaymentMethod.BANK_TRANSFER)), **common))
    assert isinstance(listed, PayablesResponse) and isinstance(one, PayableOut)
    assert paid.status is AccountStatus.PAID
    assert audited == [('Payable', 'PAY')]
