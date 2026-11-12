'''
    Cash tills: the contract.

    A till is one user's shift at the counter, for one day. It opens with the
    cash counted in the drawer, takes the sales of whoever opened it and the
    cash that leaves it, and closes with the cash counted again. Nothing is
    deleted: an expense is cancelled with who and when.

    Only cash is counted. Transfers, mobile wallets and cards are not money
    in the drawer: their totals are shown to reconcile them with the bank and the card terminal.

    An expense is money the shop paid, with its numbered voucher (boleta de
    egreso), whether or not it left a till: in cash it leaves the payer's open
    till; by transfer, QR or card, no till. What it is about is a category the
    shop defines (services, rent, petty cash...) or the supplier debt it pays:
    a purchase on the spot or an instalment of an account payable, whose
    nature needs no category.
'''
from datetime import date, time as time_type
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing import PaymentMethod
from schemas.billing_reports import MethodTotal


class CashSessionStatus(str, Enum):
    '''
        Whether a till still takes movements.
    '''
    OPEN = 'OPEN'
    CLOSED = 'CLOSED'


class ExpenseError(str, Enum):
    '''
        Why an expense could not be served.
    '''
    EXPENSE_ON_CREDIT = 'EXPENSE_ON_CREDIT'
    EXPENSE_CATEGORY_NOT_FOUND = 'EXPENSE_CATEGORY_NOT_FOUND'
    EXPENSE_CATEGORY_INACTIVE = 'EXPENSE_CATEGORY_INACTIVE'
    EXPENSE_CATEGORY_EXISTS = 'EXPENSE_CATEGORY_EXISTS'
    EXPENSE_ALREADY_CANCELLED = 'EXPENSE_ALREADY_CANCELLED'
    EXPENSE_NOT_YOURS = 'EXPENSE_NOT_YOURS'
    CASH_EXPENSE_DATED = 'CASH_EXPENSE_DATED'
    EXPENSE_DATE_AHEAD = 'EXPENSE_DATE_AHEAD'
    EXPENSE_PAYS_PURCHASE = 'EXPENSE_PAYS_PURCHASE'


class AccountStatus(str, Enum):
    '''
        Where an account receivable or payable stands.
    '''
    OPEN = 'OPEN'
    PAID = 'PAID'
    CANCELLED = 'CANCELLED'


class MovementStatus(str, Enum):
    '''
        A cancelled expense stays on record and stops counting.
    '''
    ACTIVE = 'ACTIVE'
    CANCELLED = 'CANCELLED'


class CashOpenIn(BaseModel):
    '''
        Opening a till: the cash counted in the drawer.
    '''
    opening_cash: float = Field(..., ge = 0)


class ExpenseCategoryIn(BaseModel):
    '''
        A category of the shop's spending, new or renamed.
    '''
    name: str = Field(..., min_length = 1, max_length = 80)
    is_active: bool = True


class ExpenseCategoryOut(BaseModel):
    '''
        One category of the shop's spending.
    '''
    category_id: int
    name: str
    is_active: bool


class ExpenseCategoriesResponse(BaseModel):
    '''
        The shop's categories of spending, by name.
    '''
    items: list[ExpenseCategoryOut]


class ExpenseIn(BaseModel):
    '''
        Money the shop paid for something other than a supplier debt.
    '''
    category_id: int = Field(..., ge = 1)
    payment_method: PaymentMethod = Field(
        ..., description = "CASH leaves the payer's open till; never CREDIT."
    )
    amount: float = Field(..., gt = 0)
    supplier_id: int | None = Field(None, ge = 1, description = 'Who was paid, if registered.')
    document_number: str | None = Field(
        None, max_length = 60, description = 'The receipt or invoice of whoever was paid.'
    )
    description: str | None = Field(None, max_length = 300)
    expense_date: date | None = Field(
        None, description = 'Today when not given; a cash expense is always today.'
    )


class ExpenseQuery(BaseModel):
    '''
        Which expenses a list returns.
    '''
    date_from: date | None = None
    date_to: date | None = None
    category_id: int | None = None
    status: MovementStatus | None = None


class CashCloseIn(BaseModel):
    '''
        Closing a till: the cash counted and the note about the difference.

        The screen pre-fills the note from the difference; what arrives here is
        what the user confirmed. A manager closing somebody else's till must
        write one.
    '''
    counted_cash: float = Field(..., ge = 0)
    note: str | None = Field(None, max_length = 500)


class ExpenseOut(BaseModel):
    '''
        One expense, as recorded.
    '''
    expense_id: str
    number: str = Field(..., description = 'The voucher: series and number.')
    category_id: int | None = None
    category_name: str | None = None
    purchase_id: str | None = Field(None, description = 'The purchase paid on the spot.')
    payable_id: str | None = Field(None, description = 'The account whose instalment it paid.')
    installment_number: int | None = None
    supplier_id: int | None = None
    payment_method: PaymentMethod
    amount: float
    expense_date: date
    cash_session_id: str | None = Field(None, description = 'The till it left, when in cash.')
    document_number: str | None = None
    description: str | None = None
    status: MovementStatus
    created_by: str | None = None
    created_at: str
    cancelled_by: str | None = None
    cancelled_at: str | None = None


class ExpensesResponse(BaseModel):
    '''
        The shop's expenses, newest first.
    '''
    items: list[ExpenseOut]
    total: int
    amount: float = Field(..., description = 'What the active ones listed add up to.')


class ExpenseTotal(BaseModel):
    '''
        What one category took out of the drawer; no category is the
        supplier debts paid in cash.
    '''
    category_id: int | None = None
    category_name: str | None = None
    count: int
    total: float


class CashSessionOut(BaseModel):
    '''
        A till and its count: everything the cashier sees before closing.
    '''
    session_id: str
    user_email: str
    status: CashSessionStatus
    business_day: date
    expired: bool = Field(
        ..., description = 'Still open on a later day: it takes nothing until closed.'
    )
    opened_at: str
    opening_cash: float
    income: list[MethodTotal]
    income_total: float = Field(..., description = 'What the sales brought in; credit excluded.')
    collections: list[MethodTotal] = Field(
        default_factory = list, description = 'Instalments of sales on credit collected here.'
    )
    collections_total: float = 0.0
    expenses: list[ExpenseTotal]
    expenses_total: float
    refunds_total: float = Field(
        0.0, description = 'Cash given back with the credit notes that stand.'
    )
    expected_cash: float = Field(
        ..., description = ('Opening cash plus cash sales and collections minus active '
                            'cash expenses and refunds.')
    )
    movements: list[ExpenseOut] = Field(..., description = 'The expenses paid from the till.')
    closed_at: str | None = None
    closed_by: str | None = None
    counted_cash: float | None = None
    difference: float | None = Field(
        None, description = 'Counted minus expected: negative is missing cash.'
    )
    note: str | None = None


class CashSessionsResponse(BaseModel):
    '''
        A list of tills, newest first.
    '''
    items: list[CashSessionOut]


class CashAlert(BaseModel):
    '''
        A till that should be closed: open past the shop's alert time, or
        left open from an earlier day.
    '''
    session_id: str
    user_email: str
    business_day: date
    opened_at: str
    expired: bool


class CashAlertsResponse(BaseModel):
    '''
        The tills to close now. Empty when the shop set no alert time and no
        till was left open from an earlier day.
    '''
    alert_time: time_type | None = None
    items: list[CashAlert]


# --- grouped arguments -------------------------------------------------------
# A controller carries the resource, the owner, `request` and `current_user`
# for the decorators; what the operation is about travels as one argument.

class TillRef(BaseModel):
    '''
        One till, and whether the caller may see every till of the shop.
    '''
    session_id: str = Field(..., min_length = 1, max_length = 120)
    is_manager: bool = False


class TillQuery(BaseModel):
    '''
        Which tills a list returns, and for whom.
    '''
    is_manager: bool = False
    user_email: str | None = Field(None, max_length = 100)
    date_from: date | None = None
    date_to: date | None = None


class TillClose(BaseModel):
    '''
        Closing one till, by its user or by a manager.
    '''
    session_id: str = Field(..., min_length = 1, max_length = 120)
    is_manager: bool = False
    closing: CashCloseIn
