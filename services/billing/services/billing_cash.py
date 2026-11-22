'''
    Cash tills: opening, the count and the closing.

    A till is one user's shift for one day. The day matters: reconciliations
    are daily and cashiers are often temporary, so a till left open overnight
    takes nothing more until somebody closes it.

    The expected cash is never stored while the till is open: it is computed
    every time from the sales, the collections, the expenses and supplier
    payments paid from it and the cash refunds of its credit notes, so a
    cancelled sale, expense or note cannot leave a stale figure behind.
    Closing freezes it next to the count. The expenses themselves live in
    `billing_expenses.py`, the supplier payments in `billing_payables.py`.

    The payment vouchers due are the day's checkpoint: while one due today
    or earlier is still DUE no till opens, so the manager knows and decides;
    the ones taken out of DUE for the day and not paid are DUE again when the
    last open till closes.
'''
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError
)
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing_cash import Expense
from models.billing_records import SALE_SORT_KEY, SALES_TABLE
from schemas.billing import BillingError, PaymentMethod, SaleStatus
from schemas.billing_reports import MethodTotal
from schemas.billing_payables import PayableError
from schemas.billing_returns import ReturnError
from schemas.billing_cash import (
    CashAlert,
    CashAlertsResponse,
    CashCloseIn,
    CashOpenIn,
    CashSessionOut,
    CashSessionsResponse,
    CashSessionStatus,
    ExpenseTotal,
    MovementStatus,
    VoucherStatus
)
from services.billing import MONEY_DECIMALS, get_settings
from services.billing_store import get_item, read_partition, SortBounds
from services.billing_cash_sessions import (
    back_to_due,
    close,
    due_vouchers,
    expense_out,
    find_session,
    new_session,
    open_sessions,
    session_expenses,
    session_record,
    session_refunds,
    session_vouchers,
    sessions_between,
    voucher_out
)
from services.billing_payments import method_totals, till_payments
from services.billing_receivable_records import session_collections



@dataclass(frozen = True)
class Viewer:
    '''
        Who is asking, and whether they see every till of the shop.
    '''
    email: str
    is_manager: bool


@dataclass(frozen = True)
class TillFilter:
    '''
        Which tills a list returns.
    '''
    user_email: str | None = None
    date_from: str | None = None
    date_to: str | None = None


def now() -> datetime:
    '''
        The current moment in the service timezone. A function of its own so
        the tests can move the clock to the next day.

        Returns:
            datetime: Aware datetime.
    '''
    return get_current_time_gmt()


def _stamp() -> str:
    '''
        The current moment as stored.

        Returns:
            str: ISO 8601 to the second.
    '''
    return now().isoformat(timespec = 'seconds')


def _money(value: float) -> float:
    '''
        An amount rounded as money.

        Args:
            value (float): The amount.

        Returns:
            float: Rounded to two decimals.
    '''
    return round(value, MONEY_DECIMALS)


# --- reading -----------------------------------------------------------------

def _read_session(
    db: Session,
    owner: str,
    session_id: str
) -> dict[str, Any] | None:
    '''
        One till of the shop, or None.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            session_id (str): The till.

        Returns:
            dict[str, Any] | None: The stored till.
    '''
    row = find_session(db, owner, session_id)
    return session_record(row) if row else None


def _visible_session(
    db: Session,
    owner: str,
    viewer: Viewer,
    session_id: str
) -> dict[str, Any]:
    '''
        A till the viewer may see. Somebody else's, for a seller, answers like
        one that does not exist.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who asks.
            session_id (str): The till.

        Returns:
            dict[str, Any]: The stored till.

        Raises:
            RegisterNotFoundError: No such till for this viewer.
    '''
    stored = _read_session(db, owner, session_id)
    if stored is None or (not viewer.is_manager and stored['user_email'] != viewer.email):
        raise RegisterNotFoundError(detail = BillingError.CASH_SESSION_NOT_FOUND.value)
    return stored


def _open_sessions(
    db: Session,
    owner: str
) -> list[dict[str, Any]]:
    '''
        Every till of the shop still open.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            list[dict[str, Any]]: Open tills, oldest first.
    '''
    return open_sessions(db, owner)


def _is_expired(stored: dict[str, Any]) -> bool:
    '''
        Whether an open till belongs to an earlier day.

        Args:
            stored (dict[str, Any]): The till.

        Returns:
            bool: True when it should have been closed already.
    '''
    return (stored['status'] == CashSessionStatus.OPEN.value
            and stored['business_day'] < now().date().isoformat())


def _session_sales(
    db: Session,
    owner: str,
    stored: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    '''
        What the sales of a till brought in: the issued ones and those an
        exchange replaced, whose money stayed here; and apart, the sales
        modified by an exchange, only for the difference they added (or
        gave back), the surplus of a modified sale.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The till.

        Returns:
            tuple[list[dict[str, Any]], list[dict[str, Any]]]: The sales and
                the exchanges, each with the payments it counts here.
    '''
    sales = read_partition(db, SALES_TABLE, owner,
                           SortBounds(SALE_SORT_KEY, between = {'from': stored['opened_at']}))
    counted, exchanges = [], []
    for sale in sales:
        if sale.get('cash_session_id') != stored['session_id']:
            continue
        if sale['status'] == SaleStatus.ISSUED.value and sale.get('replaces_sale_id'):
            # An exchange counts here only for the difference.
            payments = till_payments(sale, get_item(db, SALES_TABLE, owner,
                                                    sale['replaces_sale_id']))
            if payments:
                exchanges.append({**sale, 'payments': payments})
        elif sale['status'] == SaleStatus.ISSUED.value or sale.get('replaced_by_sale_id'):
            # Exchanged, its money stayed in this till.
            counted.append(sale)
    return counted, exchanges


def _summary(
    db: Session,
    owner: str,
    stored: dict[str, Any]
) -> CashSessionOut:
    '''
        A till and its count.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The till.

        Returns:
            CashSessionOut: Income by method, expenses by category and the
                expected cash.
    '''
    income, modified = (method_totals(rows) for rows in _session_sales(db, owner, stored))
    movements = session_expenses(db, stored['session_id'])
    # Only what was paid in cash left the drawer; the rest is on the list.
    expenses = _expense_totals([row for row in movements if row.status is MovementStatus.ACTIVE
                                and row.payment_method is PaymentMethod.CASH])
    collections = _collection_totals(session_collections(db, stored['session_id']))
    cash_in = sum(row.total for row in income + collections + modified
                  if row.payment_method is PaymentMethod.CASH)
    expenses_total = _money(sum(row.total for row in expenses))
    refunds_total = _money(session_refunds(db, stored['session_id']))
    vouchers = session_vouchers(db, stored['session_id'])
    supplier_total = _money(sum(float(row.amount) for row in vouchers
                                if row.payment_method is PaymentMethod.CASH))
    # Neither stored: what the till should hold comes from what points to it.
    expected = _money(stored['opening_cash'] + cash_in - expenses_total - supplier_total
                      - refunds_total)
    counted = stored.get('counted_cash')

    return CashSessionOut(
        **{key: stored.get(key) for key in (
            'session_id', 'user_email', 'status', 'business_day', 'opened_at',
            'opening_cash', 'closed_at', 'closed_by', 'counted_cash', 'note'
        )},
        difference = _money(counted - expected) if counted is not None else None,
        expired = _is_expired(stored),
        income = income,
        # The part sold on credit brought nothing in: it is collected later.
        income_total = _money(sum(row.total for row in income
                                  if row.payment_method is not PaymentMethod.CREDIT)),
        collections = collections,
        collections_total = _money(sum(row.total for row in collections)),
        modified_sales = modified,
        modified_sales_total = _money(sum(row.total for row in modified)),
        expenses = expenses,
        expenses_total = expenses_total,
        refunds_total = refunds_total,
        supplier_payments = [voucher_out(row) for row in vouchers],
        supplier_payments_total = supplier_total,
        expected_cash = expected,
        movements = [expense_out(row) for row in movements]
    )


def _expense_totals(active: list[Expense]) -> list[ExpenseTotal]:
    '''
        What each type of expense took out of the drawer.

        Args:
            active (list[Expense]): The till's active expenses.

        Returns:
            list[ExpenseTotal]: One row per category, in order of first use.
    '''
    groups: dict[int | None, list[Expense]] = {}
    for row in active:
        groups.setdefault(row.expense_category_id, []).append(row)
    return [ExpenseTotal(category_id = category_id,
                         category_name = rows[0].category.name if rows[0].category else None,
                         count = len(rows), total = _money(sum(float(row.amount) for row in rows)))
            for category_id, rows in groups.items()]


def _collection_totals(parts: list[tuple[PaymentMethod, float]]) -> list[MethodTotal]:
    '''
        What each method brought in through the instalments collected.

        Args:
            parts (list[tuple[PaymentMethod, float]]): (method, amount) of
                each active collection of the till.

        Returns:
            list[MethodTotal]: One row per method used, in the enum's order.
    '''
    totals: dict[PaymentMethod, list[float]] = {}
    for method, amount in parts:
        totals.setdefault(method, []).append(amount)
    return [MethodTotal(payment_method = method, count = len(totals[method]),
                        total = _money(sum(totals[method])))
            for method in PaymentMethod if method in totals]


# --- opening and selling -----------------------------------------------------

def open_session(
    db: Session,
    owner: str,
    user_email: str,
    opening: CashOpenIn
) -> CashSessionOut:
    '''
        Opens the user's till with the cash counted in the drawer.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            user_email (str): Who opens it.
            opening (CashOpenIn): The counted cash.

        Returns:
            CashSessionOut: The open till.

        Raises:
            RegisterAlreadyExistsError: The user already has a till open today.
            InvalidInputError: The user left a till open on an earlier day,
                or a payment voucher due is still DUE (PAYMENTS_DUE).
    '''
    for stored in _open_sessions(db, owner):
        if stored['user_email'] != user_email:
            continue
        if _is_expired(stored):
            raise InvalidInputError(detail = BillingError.CASH_SESSION_EXPIRED.value)
        raise RegisterAlreadyExistsError(detail = BillingError.CASH_SESSION_ALREADY_OPEN.value)
    if any(row.status is VoucherStatus.DUE for row in due_vouchers(db, owner)):
        raise InvalidInputError(detail = PayableError.PAYMENTS_DUE.value)

    stored = new_session(db, owner, user_email, _money(opening.opening_cash))
    message = f'Till opened by {user_email} for {owner} with {stored["opening_cash"]}.'
    logger.info(message)
    return _summary(db, owner, stored)


def current_session(
    db: Session,
    owner: str,
    user_email: str
) -> CashSessionOut:
    '''
        The user's open till, expired or not.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            user_email (str): Who asks.

        Returns:
            CashSessionOut: The open till and its count.

        Raises:
            RegisterNotFoundError: The user has no till open.
    '''
    for stored in _open_sessions(db, owner):
        if stored['user_email'] == user_email:
            return _summary(db, owner, stored)
    raise RegisterNotFoundError(detail = BillingError.CASH_SESSION_NOT_FOUND.value)


def require_sale_session(
    db: Session,
    owner: str,
    user_email: str
) -> str:
    '''
        The till a sale goes into. Called before any stock moves: a refused
        sale must not have touched a shelf.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            user_email (str): Who sells.

        Returns:
            str: The till identifier.

        Raises:
            InvalidInputError: No till open, or only one from an earlier day.
    '''
    for stored in _open_sessions(db, owner):
        if stored['user_email'] != user_email:
            continue
        if _is_expired(stored):
            raise InvalidInputError(detail = BillingError.CASH_SESSION_EXPIRED.value)
        return stored['session_id']
    raise InvalidInputError(detail = BillingError.CASH_SESSION_REQUIRED.value)


# --- what a till holds -------------------------------------------------------

def expected_cash(
    db: Session,
    owner: str,
    session_id: str
) -> float:
    '''
        The cash a till should hold right now.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            session_id (str): The till.

        Returns:
            float: Opening cash plus cash sales minus what left.
    '''
    stored = _read_session(db, owner, session_id)
    return _summary(db, owner, stored).expected_cash


def require_cash(
    db: Session,
    owner: str,
    session_id: str,
    amount: float
) -> None:
    '''
        Refuses cash a till does not hold: a refund the drawer cannot pay
        must not reach the SIN.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            session_id (str): The till.
            amount (float): The cash that would leave it.

        Raises:
            InvalidInputError: EXPENSE_EXCEEDS_CASH.
    '''
    if amount > expected_cash(db, owner, session_id):
        raise InvalidInputError(detail = BillingError.EXPENSE_EXCEEDS_CASH.value)


def require_till_open(
    db: Session,
    owner: str,
    session_id: str
) -> None:
    '''
        Refuses a till that is no longer open: what it counted is frozen.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            session_id (str): The till.

        Raises:
            InvalidInputError: REFUND_TILL_CLOSED.
    '''
    stored = _read_session(db, owner, session_id)
    if stored is None or stored['status'] != CashSessionStatus.OPEN.value:
        raise InvalidInputError(detail = ReturnError.REFUND_TILL_CLOSED.value)


# --- the count and the closing -------------------------------------------------

def get_session(
    db: Session,
    owner: str,
    viewer: Viewer,
    session_id: str
) -> CashSessionOut:
    '''
        A till and its count, for its user or a manager.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who asks.
            session_id (str): The till.

        Returns:
            CashSessionOut: The till.
    '''
    return _summary(db, owner,
                    _visible_session(db, owner, viewer, session_id))


def close_session(
    db: Session,
    owner: str,
    viewer: Viewer,
    session_id: str,
    closing: CashCloseIn
) -> CashSessionOut:
    '''
        Closes a till against the cash counted. Its user closes it, or a
        manager with a note saying why. Closing the last open till puts back
        to DUE the vouchers taken out of it for the day and not paid, and
        tells which.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who closes it.
            session_id (str): The till.
            closing (CashCloseIn): Counted cash and the note.

        Returns:
            CashSessionOut: The closed till, with expected and difference.

        Raises:
            RegisterNotFoundError: A till the viewer may not see.
            InvalidInputError: Already closed, or a manager without a note.
    '''
    stored = _visible_session(db, owner, viewer, session_id)
    if stored['status'] != CashSessionStatus.OPEN.value:
        raise InvalidInputError(detail = BillingError.CASH_SESSION_CLOSED.value)
    note = (closing.note or '').strip() or None
    if stored['user_email'] != viewer.email and note is None:
        raise InvalidInputError(detail = BillingError.CLOSING_NOTE_REQUIRED.value)

    expected = _summary(db, owner, stored).expected_cash
    stored = close(db, find_session(db, owner, session_id), {
        'closed_at': _stamp(), 'closed_by': viewer.email,
        'counted_cash': _money(closing.counted_cash), 'note': note})

    back = back_to_due(db, owner) if not _open_sessions(db, owner) else []

    message = (f'Till {session_id} of {stored["user_email"]} closed by {viewer.email}: '
               f'expected {expected}, counted {stored["counted_cash"]}; '
               f'{len(back)} voucher(s) DUE again.')
    logger.info(message)
    return _summary(db, owner, stored).model_copy(
        update = {'vouchers_back_due': [voucher_out(row) for row in back]})


def list_sessions(
    db: Session,
    owner: str,
    viewer: Viewer,
    till_filter: TillFilter | None = None
) -> CashSessionsResponse:
    '''
        The tills of the shop, newest first: every user's for a manager, the
        viewer's own for anybody else.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who asks.
            till_filter (TillFilter | None): User and days to narrow to.

        Returns:
            CashSessionsResponse: The tills with their counts.
    '''
    till_filter = till_filter or TillFilter()
    days = [date.fromisoformat(day) if day else None
            for day in (till_filter.date_from, till_filter.date_to)]
    stored = sessions_between(db, owner, *days)
    user = viewer.email if not viewer.is_manager else till_filter.user_email
    return CashSessionsResponse(items = [
        _summary(db, owner, row) for row in stored
        if user is None or row['user_email'] == user
    ])


def cash_alerts(
    db: Session,
    owner: str,
    viewer: Viewer
) -> CashAlertsResponse:
    '''
        The tills to close now: open past the shop's alert time, or left open
        from an earlier day. Without an alert time only the second kind.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who asks; a seller sees only their own till.

        Returns:
            CashAlertsResponse: The alert time and the tills to close.
    '''
    alert_time = get_settings(db, owner).cash_alert_time
    late = alert_time is not None and now().time() >= alert_time
    items = [
        CashAlert(session_id = row['session_id'], user_email = row['user_email'],
                  business_day = date.fromisoformat(row['business_day']),
                  opened_at = row['opened_at'], expired = _is_expired(row))
        for row in _open_sessions(db, owner)
        if (viewer.is_manager or row['user_email'] == viewer.email)
        and (late or _is_expired(row))
    ]
    return CashAlertsResponse(alert_time = alert_time, items = items)
