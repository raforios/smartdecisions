'''
    How a purchase is paid: on the spot with an expense, or on credit.

    What they protect: a purchase on the spot is paid with an expense that
    points to it and cannot be cancelled away; in cash it leaves the
    receiver's open till, and a till that cannot pay it receives nothing;
    credit and instalments always go together.
'''
import pytest

from core.exceptions import InvalidInputError
from schemas.billing import BillingError, PaymentMethod, PurchaseLineIn, PurchaseNoteIn
from schemas.billing_cash import CashCloseIn, CashOpenIn, ExpenseError
from schemas.billing_receivables import ReceivableError
from services import billing_cash, billing_expenses, billing_purchases
from services import billing_purchase_records as records
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OWNER,
    _database,
    _laboratory,
    _register,
    _supplier_payment
)
from tests.test_billing_payables import _plan

# Bs 40 in all.
LINES = [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0, sale_price = 6.0),
         PurchaseLineIn(sku = 'PARA500', quantity = 4, unit_cost = 2.5, sale_price = 6.0)]


def _buy(
    db,
    method: PaymentMethod,
    installments = None
):
    '''The cashier receives the lines from the laboratory, paid as given.'''
    return billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
        supplier_id = _laboratory(db), payment_method = method, invoice_number = 'F-9',
        expense_category_id = _supplier_payment(db), lines = LINES,
        installments = installments), CASHIER)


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


def test_a_purchase_on_the_spot_is_paid_with_its_expense(db):
    '''By transfer: its expense points to it, carries its type, invoice and till, and stays.'''
    _register(db)
    purchase = _buy(db, PaymentMethod.BANK_TRANSFER)

    assert (purchase.payment_method, purchase.payable_id) == (PaymentMethod.BANK_TRANSFER, None)
    expense = billing_expenses.get_expense(db, OWNER, purchase.expense_id)
    assert (expense.purchase_id, expense.amount, expense.document_number) == (
        purchase.purchase_id, 40.0, 'F-9')
    assert expense.category_id == _supplier_payment(db)
    assert expense.cash_session_id == billing_cash.current_session(db, OWNER, CASHIER).session_id
    with pytest.raises(InvalidInputError) as kept:
        billing_expenses.cancel_expense(db, OWNER, Viewer(CASHIER, True), purchase.expense_id)
    assert kept.value.detail == ExpenseError.EXPENSE_PAYS_PURCHASE.value


def test_a_purchase_in_cash_leaves_the_receivers_till(db):
    '''Bs 100 in the drawer, Bs 40 paid: 60 expected, under the supplier-payment type.'''
    _register(db)
    session_id = _till_with(db, 100)
    purchase = _buy(db, PaymentMethod.CASH)

    till = billing_cash.get_session(db, OWNER, Viewer(CASHIER, False), session_id)
    assert till.expected_cash == 60
    assert [(row.category_id, row.total) for row in till.expenses] == [
        (_supplier_payment(db), 40.0)]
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


def test_nothing_is_received_without_an_open_till_nor_paid_without_its_type(db):
    '''Without a till, not even on credit; on the spot, without a type of expense.'''
    _register(db)
    till = billing_cash.current_session(db, OWNER, CASHIER)
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), till.session_id,
                               CashCloseIn(counted_cash = 0))
    with pytest.raises(InvalidInputError) as no_till:
        _buy(db, PaymentMethod.CREDIT, _plan(40.0))
    assert no_till.value.detail == BillingError.CASH_SESSION_REQUIRED.value
    billing_cash.open_session(db, OWNER, CASHIER, CashOpenIn(opening_cash = 0))
    with pytest.raises(InvalidInputError) as no_type:
        billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
            supplier_id = _laboratory(db), payment_method = PaymentMethod.BANK_TRANSFER,
            lines = LINES), CASHIER)
    assert no_type.value.detail == ExpenseError.EXPENSE_CATEGORY_REQUIRED.value
    assert not records.shop_purchases(db, OWNER)
