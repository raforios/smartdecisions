'''
    Tests for the shop's expenses and their categories: one per rule, the
    document each type asks for among them. The till side (a cash expense
    lowers what the till should hold) is in `test_billing_cash.py`.
'''
import pytest

from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError
)
from core.utils import get_current_time_gmt
from schemas.billing import BillingError, PaymentMethod
from schemas.billing_cash import (
    CashCloseIn,
    CashOpenIn,
    ExpenseCategoryIn,
    ExpenseError,
    ExpenseIn,
    ExpenseQuery,
    MovementStatus
)
from services import billing_cash, billing_expenses
from services.billing_cash import Viewer
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    OTHER_OWNER,
    OWNER,
    _database
)

MANAGER = 'gerente@farmacia.bo'


def _category(
    db,
    name = 'Servicios'
) -> int:
    '''
        A category of the demo shop.

        Args:
            db (Session): The database session.
            name (str): Its name.

        Returns:
            int: Its id.
    '''
    return billing_expenses.create_category(db, OWNER, ExpenseCategoryIn(name = name)
                                            ).category_id


def _pay(
    db,
    method = PaymentMethod.BANK_TRANSFER,
    **fields
):
    '''
        The cashier pays Bs 50 of the first category.

        Args:
            db (Session): The database session.
            method (PaymentMethod): How.
            fields: Anything else of the expense.

        Returns:
            ExpenseOut: The expense.
    '''
    category_id = fields.pop('category_id', None) or _category(db)
    fields.setdefault('document_number', 'R-1')
    return billing_expenses.add_expense(db, OWNER, CASHIER, ExpenseIn(
        category_id = category_id, payment_method = method, amount = 50, **fields))


def _refused(call) -> str:
    '''
        The code an operation was refused with.

        Args:
            call: The operation, without arguments.

        Returns:
            str: The detail of the error.
    '''
    with pytest.raises((InvalidInputError, RegisterNotFoundError,
                        RegisterAlreadyExistsError)) as refused:
        call()
    return refused.value.detail


def test_a_transfer_is_paid_within_the_till_without_touching_its_drawer(db):
    '''By transfer: numbered, of today, in the cashier's till, and its drawer untouched.'''
    expense = _pay(db, document_number = 'F-77')
    till = billing_cash.current_session(db, OWNER, CASHIER)

    assert (expense.number, expense.expense_date, expense.cash_session_id) == (
        'E-000001', get_current_time_gmt().date(), till.session_id)
    assert expense.category_name == 'Servicios' and expense.document_number == 'F-77'
    assert till.expenses_total == 0 and [one.number for one in till.movements] == ['E-000001']


def test_each_type_asks_for_its_document(db):
    '''With the invoice required, its number; otherwise a receipt number or a reason.'''
    utilities = billing_expenses.create_category(db, OWNER, ExpenseCategoryIn(
        name = 'Luz y agua', requires_invoice = True))
    assert utilities.requires_invoice is True
    errands = _category(db, 'Gastos varios')

    assert _refused(lambda: _pay(db, category_id = utilities.category_id, document_number = None,
                                 description = 'Luz')
                    ) == ExpenseError.EXPENSE_NEEDS_INVOICE.value
    assert _refused(lambda: _pay(db, category_id = errands, document_number = ' ')
                    ) == ExpenseError.EXPENSE_NEEDS_RECEIPT_OR_REASON.value
    assert _pay(db, category_id = errands, document_number = None,
                description = 'Botellón de agua').description == 'Botellón de agua'
    assert _pay(db, category_id = utilities.category_id, document_number = 'F-12'
                ).document_number == 'F-12'


def test_nothing_is_paid_on_credit_nor_without_an_open_till(db):
    '''Credit is not a way of paying; without a till, not even by transfer; cash by default.'''
    category_id = _category(db)

    assert _refused(lambda: _pay(db, PaymentMethod.CREDIT, category_id = category_id)
                    ) == ExpenseError.EXPENSE_ON_CREDIT.value
    assert _refused(lambda: billing_expenses.add_expense(db, OWNER, MANAGER, ExpenseIn(
        category_id = category_id, payment_method = PaymentMethod.BANK_TRANSFER, amount = 50,
        document_number = 'R-1'))
                    ) == BillingError.CASH_SESSION_REQUIRED.value
    assert ExpenseIn(category_id = category_id, amount = 50).payment_method is PaymentMethod.CASH


def test_a_cash_expense_needs_the_cash_in_the_till(db):
    '''The cashier's till opened at zero: Bs 50 in cash are refused.'''
    assert _refused(lambda: _pay(db, PaymentMethod.CASH)
                    ) == BillingError.EXPENSE_EXCEEDS_CASH.value


def test_an_inactive_or_unknown_category_is_refused(db):
    '''Switched off, a category takes no new expense; another shop's does not exist.'''
    category_id = _category(db)
    billing_expenses.update_category(db, OWNER, category_id,
                                     ExpenseCategoryIn(name = 'Servicios', is_active = False))

    assert _refused(lambda: _pay(db, category_id = category_id)
                    ) == ExpenseError.EXPENSE_CATEGORY_INACTIVE.value
    assert _refused(lambda: _pay(db, category_id = category_id + 1)
                    ) == ExpenseError.EXPENSE_CATEGORY_NOT_FOUND.value


def test_a_category_name_is_used_once(db):
    '''Neither a new one nor a rename may repeat a name of the shop.'''
    _category(db, 'Servicios')
    rent = _category(db, 'Alquiler')

    assert _refused(lambda: _category(db, 'Servicios')
                    ) == ExpenseError.EXPENSE_CATEGORY_EXISTS.value
    assert _refused(lambda: billing_expenses.update_category(
        db, OWNER, rent, ExpenseCategoryIn(name = 'Servicios'))
                    ) == ExpenseError.EXPENSE_CATEGORY_EXISTS.value


def test_only_its_payer_or_a_manager_cancels_and_only_once(db):
    '''Another seller may not; a manager may, and it stays on record with who.'''
    expense = _pay(db)

    assert _refused(lambda: billing_expenses.cancel_expense(
        db, OWNER, Viewer('otro@farmacia.bo', False), expense.expense_id)
                    ) == ExpenseError.EXPENSE_NOT_YOURS.value
    cancelled = billing_expenses.cancel_expense(db, OWNER, Viewer(MANAGER, True),
                                                expense.expense_id)
    assert (cancelled.status, cancelled.cancelled_by) == (MovementStatus.CANCELLED, MANAGER)
    assert _refused(lambda: billing_expenses.cancel_expense(
        db, OWNER, Viewer(MANAGER, True), expense.expense_id)
                    ) == ExpenseError.EXPENSE_ALREADY_CANCELLED.value


def test_a_cash_expense_stands_once_its_till_closed(db):
    '''What a closed till counted is frozen.'''
    session_id = billing_cash.current_session(db, OWNER, CASHIER).session_id
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), session_id,
                               CashCloseIn(counted_cash = 0))
    billing_cash.open_session(db, OWNER, CASHIER, CashOpenIn(opening_cash = 100))
    expense = _pay(db, PaymentMethod.CASH)
    till = billing_cash.current_session(db, OWNER, CASHIER)
    billing_cash.close_session(db, OWNER, Viewer(CASHIER, False), till.session_id,
                               CashCloseIn(counted_cash = 50))

    assert _refused(lambda: billing_expenses.cancel_expense(
        db, OWNER, Viewer(CASHIER, False), expense.expense_id)
                    ) == BillingError.CASH_SESSION_CLOSED.value


def test_the_list_narrows_and_another_shop_sees_nothing(db):
    '''By category and status; the total counts only the active ones.'''
    services = _category(db, 'Servicios')
    rent = _category(db, 'Alquiler')
    _pay(db, category_id = services)
    cancelled = _pay(db, category_id = rent)
    billing_expenses.cancel_expense(db, OWNER, Viewer(CASHIER, False), cancelled.expense_id)

    every = billing_expenses.list_expenses(db, OWNER, ExpenseQuery())
    assert (every.total, every.amount) == (2, 50)
    assert billing_expenses.list_expenses(
        db, OWNER, ExpenseQuery(category_id = rent)).items[0].expense_id == cancelled.expense_id
    assert billing_expenses.list_expenses(
        db, OWNER, ExpenseQuery(status = MovementStatus.ACTIVE)).total == 1
    assert _refused(lambda: billing_expenses.get_expense(db, OTHER_OWNER, cancelled.expense_id)
                    ) == BillingError.EXPENSE_NOT_FOUND.value
