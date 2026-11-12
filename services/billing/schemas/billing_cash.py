'''
    Cash tills: the contract.

    A till is one user's shift at the counter, for one day. It opens with the
    cash counted in the drawer, takes the sales of whoever opened it and the
    cash that leaves it, and closes with the cash counted again. Nothing is
    deleted: an expense is cancelled with who and when.

    Only cash is counted. Transfers, mobile wallets and cards are not money
    in the drawer: their totals are shown to reconcile them with the bank and the card terminal.
'''
from datetime import date, time as time_type
from enum import Enum

from pydantic import BaseModel, Field

from schemas.billing_reports import MethodTotal


class CashSessionStatus(str, Enum):
    '''
        Whether a till still takes movements.
    '''
    OPEN = 'OPEN'
    CLOSED = 'CLOSED'


class ExpenseType(str, Enum):
    '''
        Why cash left the drawer.
    '''
    SUPPLIER_PAYMENT = 'SUPPLIER_PAYMENT'
    SERVICE_PAYMENT = 'SERVICE_PAYMENT'
    PETTY_CASH = 'PETTY_CASH'
    # Only a return accepted by the SIN writes it (`billing_returns.py`).
    REFUND = 'REFUND'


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


class ExpenseIn(BaseModel):
    '''
        Cash leaving the open till.
    '''
    expense_type: ExpenseType
    amount: float = Field(..., gt = 0)
    concept: str = Field(..., min_length = 1, max_length = 200)
    purchase_id: str | None = Field(
        None, max_length = 120,
        description = 'Delivery note the supplier payment settles, when there is one.'
    )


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
        One expense of a till, as recorded.
    '''
    movement_id: str
    expense_type: ExpenseType
    amount: float
    concept: str
    purchase_id: str | None = None
    status: MovementStatus
    created_by: str
    created_at: str
    cancelled_by: str | None = None
    cancelled_at: str | None = None


class ExpenseTotal(BaseModel):
    '''
        What one kind of expense took out of the drawer.
    '''
    expense_type: ExpenseType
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
    expected_cash: float = Field(
        ..., description = 'Opening cash plus cash sales and collections minus active expenses.'
    )
    movements: list[ExpenseOut]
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


class TillExpense(BaseModel):
    '''
        An expense and the till it leaves.
    '''
    session_id: str = Field(..., min_length = 1, max_length = 120)
    expense: ExpenseIn


class TillExpenseRef(BaseModel):
    '''
        One expense of one till.
    '''
    session_id: str = Field(..., min_length = 1, max_length = 120)
    movement_id: str = Field(..., min_length = 1, max_length = 60)


class TillClose(BaseModel):
    '''
        Closing one till, by its user or by a manager.
    '''
    session_id: str = Field(..., min_length = 1, max_length = 120)
    is_manager: bool = False
    closing: CashCloseIn
