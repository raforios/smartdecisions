'''
    How a delivery without an order is paid: on the spot with its voucher, or
    on credit with its instalments.

    What they protect: a delivery on the spot opens its account with one
    voucher paid at once, closed with the supplier's invoice, in the
    receiver's open till; in cash it leaves that till, and a till that cannot
    pay it receives nothing; credit and instalments always go together, and
    nothing is received without an open till nor paid without the invoice.
'''
import pytest

from core.exceptions import InvalidInputError
from schemas.billing import BillingError, PaymentMethod, PurchaseLineIn, PurchaseNoteIn
from schemas.billing_cash import AccountStatus, CashCloseIn, CashOpenIn, VoucherStatus
from schemas.billing_payables import PayableError
from schemas.billing_receivables import ReceivableError
from services import billing_cash, billing_payables, billing_purchases
from services import billing_purchase_records as records
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OWNER,
    _database,
    _laboratory,
    _register
)
from tests.test_billing_payables import _plan

# Bs 40 in all.
LINES = [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0, sale_price = 6.0),
         PurchaseLineIn(sku = 'PARA500', quantity = 4, unit_cost = 2.5, sale_price = 6.0)]


def _buy(
    db,
    method: PaymentMethod,
    installments = None,
    invoice: str | None = 'F-9'
):
    '''The cashier receives the lines from the laboratory, paid as given.'''
    return billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
        supplier_id = _laboratory(db), payment_method = method, invoice_number = invoice,
        lines = LINES, installments = installments), CASHIER)


def _till_with(
    db,
    cash: float
) -> str:
    '''The cashier's till of the fixture closed, and another opened with `cash`.'''
    till = billing_cash.current_session(db, OWNER, CASHIER)
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), till.session_id,
                               CashCloseIn(counted_cash = 0))
    return billing_cash.open_session(db, OWNER, CASHIER,
                                     CashOpenIn(opening_cash = cash)).session_id


def test_a_purchase_on_the_spot_is_paid_with_its_voucher(db):
    '''By transfer: one voucher paid at once, with its invoice and till; the account PAID.'''
    _register(db)
    purchase = _buy(db, PaymentMethod.BANK_TRANSFER)

    assert (purchase.payment_method, purchase.voucher_number) == (PaymentMethod.BANK_TRANSFER, 1)
    account = billing_payables.get_payable(db, OWNER, purchase.payable_id)
    assert (account.status, account.on_credit, account.purchase_id) == (
        AccountStatus.PAID, False, purchase.purchase_id)
    voucher = account.vouchers[0]
    assert (voucher.status, voucher.amount, voucher.document_number) == (
        VoucherStatus.PAID, 40.0, 'F-9')
    assert voucher.cash_session_id == billing_cash.current_session(db, OWNER, CASHIER).session_id


def test_a_purchase_in_cash_leaves_the_receivers_till(db):
    '''Bs 100 in the drawer, Bs 40 paid: 60 expected, as a supplier payment.'''
    _register(db)
    session_id = _till_with(db, 100)
    purchase = _buy(db, PaymentMethod.CASH)

    till = billing_cash.get_session(db, OWNER, Viewer(CASHIER, False), session_id)
    assert (till.expected_cash, till.supplier_payments_total, till.expenses) == (60, 40.0, [])
    assert [row.amount for row in till.supplier_payments] == [40.0]
    assert records.find_purchase(db, OWNER, purchase.purchase_id)['payment_method'] == 'CASH'


def test_a_till_that_cannot_pay_receives_nothing(db):
    '''The fixture's till holds nothing: the purchase is refused before any lot.'''
    _register(db)
    with pytest.raises(InvalidInputError) as refused:
        _buy(db, PaymentMethod.CASH)
    assert refused.value.detail == BillingError.EXPENSE_EXCEEDS_CASH.value
    assert not records.shop_purchases(db, OWNER)


def test_credit_and_instalments_go_together(db):
    '''Credit without a plan, or a plan paid on the spot, receives nothing.'''
    _register(db)
    with pytest.raises(InvalidInputError) as no_plan:
        _buy(db, PaymentMethod.CREDIT)
    assert no_plan.value.detail == ReceivableError.CREDIT_NEEDS_INSTALLMENTS.value
    with pytest.raises(InvalidInputError) as no_credit:
        _buy(db, PaymentMethod.BANK_TRANSFER, _plan(40.0))
    assert no_credit.value.detail == ReceivableError.INSTALLMENTS_WITHOUT_CREDIT.value
    assert not records.shop_purchases(db, OWNER)


def test_nothing_is_received_without_an_open_till_nor_paid_without_its_invoice(db):
    '''Without a till, not even on credit; on the spot, without the supplier's invoice.'''
    _register(db)
    till = billing_cash.current_session(db, OWNER, CASHIER)
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), till.session_id,
                               CashCloseIn(counted_cash = 0))
    with pytest.raises(InvalidInputError) as no_till:
        _buy(db, PaymentMethod.CREDIT, _plan(40.0))
    assert no_till.value.detail == BillingError.CASH_SESSION_REQUIRED.value
    billing_cash.open_session(db, OWNER, CASHIER, CashOpenIn(opening_cash = 0))
    with pytest.raises(InvalidInputError) as no_invoice:
        _buy(db, PaymentMethod.BANK_TRANSFER, invoice = None)
    assert no_invoice.value.detail == PayableError.VOUCHER_NEEDS_DOCUMENT.value
    assert not records.shop_purchases(db, OWNER)
