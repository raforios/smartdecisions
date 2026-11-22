'''
    Cash tills: the contract.

    A till is one user's shift at the counter, for one day. It opens with the
    cash counted in the drawer, takes the sales of whoever opened it and the
    cash that leaves it, and closes with the cash counted again. Nothing is
    deleted: an expense is cancelled with who and when.

    Only cash is counted. Transfers, mobile wallets and cards are not money
    in the drawer: their totals are shown to reconcile them with the bank and the card terminal.

    An expense is money the shop paid to keep running (services, supplies
    of its own, transport, technicians), with its numbered voucher (boleta de
    egreso) and the type the shop gave it; in cash it leaves the payer's open
    till. What the shop owes its suppliers is paid with the payment vouchers
    of its purchases, not with expenses.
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
    EXPENSE_NEEDS_INVOICE = 'EXPENSE_NEEDS_INVOICE'
    EXPENSE_NEEDS_RECEIPT_OR_REASON = 'EXPENSE_NEEDS_RECEIPT_OR_REASON'


class AccountStatus(str, Enum):
    '''
        Where an account receivable or payable stands.
    '''
    OPEN = 'OPEN'
    PAID = 'PAID'
    CANCELLED = 'CANCELLED'


class VoucherStatus(str, Enum):
    '''
        Where a payment voucher of a purchase stands. SCHEDULED until the
        goods arrive; DUE once in force; EXTERNAL when a manager takes it
        out of DUE for the day, to leave the cash or pay it another way, and
        back to DUE when the last till closes without it paid; PAID with the
        supplier's invoice or receipt number.
    '''
    SCHEDULED = 'SCHEDULED'
    DUE = 'DUE'
    EXTERNAL = 'EXTERNAL'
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
    requires_invoice: bool = Field(
        False, description = ('Its expenses carry the invoice number (utilities, supermarket); '
                              'otherwise a receipt number or a written reason.')
    )
    is_active: bool = True


class ExpenseCategoryOut(BaseModel):
    '''
        One category of the shop's spending.
    '''
    category_id: int
    name: str
    requires_invoice: bool
    is_active: bool


class ExpenseCategoriesResponse(BaseModel):
    '''
        The shop's categories of spending, by name.
    '''
    items: list[ExpenseCategoryOut]


class ExpenseIn(BaseModel):
    '''
        Money the shop paid to keep running. Its type says what it must
        carry: the invoice number, or else a receipt number or a reason.
    '''
    category_id: int = Field(..., ge = 1)
    payment_method: PaymentMethod = Field(
        PaymentMethod.CASH, description = (
            "Cash by default, from the payer's open till; any other way needs the till open too. "
            'Never CREDIT.')
    )
    amount: float = Field(..., gt = 0)
    supplier_id: int | None = Field(None, ge = 1, description = 'Who was paid, if registered.')
    document_number: str | None = Field(
        None, max_length = 60, description = 'The invoice or receipt of whoever was paid.'
    )
    description: str | None = Field(
        None, max_length = 300, description = 'What it was; the reason when there is no receipt.'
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
    category_id: int
    category_name: str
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
        What one category took out of the drawer.
    '''
    category_id: int
    category_name: str
    count: int
    total: float


class VoucherOut(BaseModel):
    '''
        One payment voucher of a purchase: an instalment, or the single
        payment of a purchase on the spot.
    '''
    payable_id: str
    number: int
    supplier_id: int | None = Field(None, description = 'Empty while its order has none.')
    supplier_name: str | None = None
    due_date: date
    amount: float
    status: VoucherStatus
    overdue: bool = Field(..., description = 'Due before today and not paid.')
    payment_method: PaymentMethod | None = None
    document_number: str | None = Field(None, description = "The supplier's invoice or receipt.")
    cash_session_id: str | None = Field(None, description = 'The till that paid it.')
    paid_by: str | None = None
    paid_at: str | None = None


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
    modified_sales: list[MethodTotal] = Field(
        default_factory = list, description = (
            'The surplus of the sales modified here by an exchange: only the difference, the '
            'sale replaced counting in its own till.')
    )
    modified_sales_total: float = 0.0
    expenses: list[ExpenseTotal]
    expenses_total: float
    refunds_total: float = Field(
        0.0, description = 'Cash given back with the credit notes that stand.'
    )
    supplier_payments: list[VoucherOut] = Field(
        default_factory = list, description = 'The payment vouchers paid from the till.'
    )
    supplier_payments_total: float = Field(0.0, description = 'What of them left in cash.')
    expected_cash: float = Field(
        ..., description = ('Opening cash plus cash sales, collections and modified sales '
                            'minus active cash expenses, supplier payments and refunds.')
    )
    movements: list[ExpenseOut] = Field(..., description = 'The expenses paid from the till.')
    vouchers_back_due: list[VoucherOut] = Field(
        default_factory = list, description = (
            'On closing the last open till: the vouchers taken out of DUE for the day and not '
            'paid, which are DUE again.')
    )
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
