'''
    Accounts payable and their payment vouchers.

    What they protect: a delivery on credit without an order opens its
    account with its vouchers in force; a plan that does not add up receives
    nothing; a voucher is paid whole and closed with the supplier's document,
    the account PAID once every voucher is; a DUE voucher due today keeps the
    tills from opening until a manager takes it out of DUE for the day, and
    if it is not paid it is DUE again when the last till closes.
'''
import asyncio
from datetime import timedelta

import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.utils import get_current_time_gmt
from controllers import billing_payables as controllers
from schemas.billing import BillingError, InstallmentIn, PaymentMethod, PurchaseLineIn
from schemas.billing import PurchaseNoteIn
from schemas.billing_cash import AccountStatus, CashCloseIn, CashOpenIn, VoucherStatus
from schemas.billing_payables import (
    DueVouchersResponse,
    PayableError,
    PayableOut,
    PayablesResponse,
    VoucherPayment,
    VoucherPaymentIn,
    VoucherRef
)
from schemas.billing_receivables import ReceivableError
from services import billing_cash, billing_payables, billing_purchases, billing_stock
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OWNER,
    _database,
    _laboratory,
    _register
)
from tests.test_controllers import _audited # pylint: disable=unused-import

LINES = [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0, sale_price = 6.0)]
TODAY = get_current_time_gmt().date()


def _plan(*amounts: float) -> list[InstallmentIn]:
    '''Instalments every thirty days.'''
    return [InstallmentIn(due_date = TODAY + timedelta(days = 30 * (index + 1)), amount = amount)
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


def _pay(
    db,
    payable_id: str,
    number: int,
    method: PaymentMethod = PaymentMethod.BANK_TRANSFER
) -> PayableOut:
    '''Pays a voucher as the cashier, with the supplier's receipt.'''
    return billing_payables.pay_voucher(db, OWNER, VoucherPayment(
        voucher = VoucherRef(payable_id = payable_id, number = number),
        payment = VoucherPaymentIn(payment_method = method, document_number = 'R-1')), CASHIER)


def _close_till(db) -> list:
    '''Closes the cashier's till; what went back to DUE.'''
    till = billing_cash.current_session(db, OWNER, CASHIER)
    return billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), till.session_id,
                                      CashCloseIn(counted_cash = 0)).vouchers_back_due


def test_a_purchase_on_credit_opens_its_account(db):
    '''It owes its total, voucher by voucher, to its supplier.'''
    purchase = _on_credit(db, _plan(10.0, 20.0))
    account = billing_payables.get_payable(db, OWNER, purchase.payable_id)
    assert (account.status, account.amount, account.balance) == (AccountStatus.OPEN, 30.0, 30.0)
    assert [(row.amount, row.status) for row in account.vouchers] == [
        (10.0, VoucherStatus.DUE), (20.0, VoucherStatus.DUE)]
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


def test_paying_every_voucher_settles_the_account(db):
    '''Each voucher paid whole with its receipt: PAID once both are.'''
    payable_id = _on_credit(db, _plan(10.0, 20.0)).payable_id
    first = _pay(db, payable_id, 1)
    assert (first.status, first.balance, first.vouchers[0].document_number) == (
        AccountStatus.OPEN, 20.0, 'R-1')
    settled = _pay(db, payable_id, 2)
    assert (settled.status, settled.balance, settled.paid) == (AccountStatus.PAID, 0.0, 30.0)


def test_a_payment_is_refused_out_of_the_plan(db):
    '''A number it does not have, one already paid, on credit, or cash the till lacks.'''
    payable_id = _on_credit(db, _plan(10.0, 20.0)).payable_id
    with pytest.raises(RegisterNotFoundError) as missing:
        _pay(db, payable_id, 3)
    assert missing.value.detail == PayableError.VOUCHER_NOT_FOUND.value
    with pytest.raises(InvalidInputError) as on_credit:
        _pay(db, payable_id, 1, PaymentMethod.CREDIT)
    assert on_credit.value.detail == PayableError.VOUCHER_ON_CREDIT.value
    with pytest.raises(InvalidInputError) as no_cash:
        _pay(db, payable_id, 1, PaymentMethod.CASH)
    assert no_cash.value.detail == BillingError.EXPENSE_EXCEEDS_CASH.value
    _pay(db, payable_id, 1)
    with pytest.raises(InvalidInputError) as paid:
        _pay(db, payable_id, 1)
    assert paid.value.detail == PayableError.VOUCHER_NOT_DUE.value


def test_a_voucher_due_stops_the_opening_until_taken_out_for_the_day(db):
    '''DUE today: no till opens; taken out it opens; unpaid at the closing, DUE again.'''
    payable_id = _on_credit(db, [InstallmentIn(due_date = TODAY, amount = 10.0),
                                 *_plan(20.0)]).payable_id
    due = billing_payables.list_due(db, OWNER)
    assert (due.blocking, due.total, [row.number for row in due.items]) == (True, 10.0, [1])
    assert not _close_till(db)
    with pytest.raises(InvalidInputError) as blocked:
        billing_cash.open_session(db, OWNER, CASHIER, CashOpenIn(opening_cash = 50))
    assert blocked.value.detail == PayableError.PAYMENTS_DUE.value

    voucher = VoucherRef(payable_id = payable_id, number = 1)
    billing_payables.take_out_for_day(db, OWNER, voucher, CASHIER)
    assert billing_payables.list_due(db, OWNER).blocking is False
    billing_cash.open_session(db, OWNER, CASHIER, CashOpenIn(opening_cash = 50))
    assert [(row.number, row.status) for row in _close_till(db)] == [(1, VoucherStatus.DUE)]
    assert billing_payables.list_due(db, OWNER).blocking is True

    billing_payables.take_out_for_day(db, OWNER, voucher, CASHIER)
    with pytest.raises(InvalidInputError) as twice:
        billing_payables.take_out_for_day(db, OWNER, voucher, CASHIER)
    assert twice.value.detail == PayableError.VOUCHER_NOT_DUE.value
    session_id = billing_cash.open_session(db, OWNER, CASHIER,
                                           CashOpenIn(opening_cash = 50)).session_id
    _pay(db, payable_id, 1, PaymentMethod.CASH)
    till = billing_cash.get_session(db, OWNER, Viewer(CASHIER, False), session_id)
    assert (till.supplier_payments_total, till.expected_cash) == (10.0, 40.0)
    assert not _close_till(db)
    assert not billing_payables.list_due(db, OWNER).items


def test_the_payable_controllers_return_their_models(
    db,
    audited
):
    '''Each endpoint returns its model; taking out and paying are audited.'''
    purchase = _on_credit(db, [InstallmentIn(due_date = TODAY, amount = 30.0)])
    voucher = VoucherRef(payable_id = purchase.payable_id, number = 1)
    common = {'db': db, 'owner': OWNER, 'request': None, 'current_user': CASHIER}
    listed = asyncio.run(controllers.list_payables_controller(filters = (None, None), **common))
    one = asyncio.run(controllers.get_payable_controller(payable_id = purchase.payable_id,
                                                         **common))
    due = asyncio.run(controllers.list_due_controller(**common))
    asyncio.run(controllers.take_out_controller(voucher = voucher, **common))
    paid = asyncio.run(controllers.pay_voucher_controller(paying = VoucherPayment(
        voucher = voucher, payment = VoucherPaymentIn(
            payment_method = PaymentMethod.BANK_TRANSFER, document_number = 'R-1')), **common))
    assert isinstance(listed, PayablesResponse) and isinstance(one, PayableOut)
    assert isinstance(due, DueVouchersResponse) and paid.status is AccountStatus.PAID
    assert audited == [('Payable', 'TAKE_OUT'), ('Payable', 'PAY')]
