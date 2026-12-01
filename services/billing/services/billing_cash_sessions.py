'''
    Pharmacy billing: the tills on the relational model, as the till logic
    (`billing_cash.py`) reads them.

    A till is one user's shift at a point of sale for one business day. What
    it should hold at closing and the difference with what was counted are not
    stored: they come from its opening cash and from what points to it. The
    payment vouchers of the purchases are read here too: those paid from a
    till, those due that keep a till from opening, and those taken out of DUE
    for the day that go back to it when the last till closes.
'''
from datetime import date, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from core.utils import get_current_time_gmt
from models.billing import Branch, PointOfSale, Shop
from models.billing_cash import CashSession, Expense, Payable, PayableInstallment
from models.billing_columns import stored_time
from models.billing_inventory import Purchase, PurchaseOrder
from models.billing_sales import CreditNote, CreditNoteRefund
from schemas.billing import PaymentMethod
from schemas.billing_cash import CashSessionStatus, ExpenseOut, VoucherOut, VoucherStatus
from schemas.billing_siat import InvoiceState
from services.billing_shop import shop_of, working_point


def session_record(row: CashSession) -> dict[str, Any]:
    '''
        A till as the till logic reads it.

        Args:
            row (CashSession): The till.

        Returns:
            dict[str, Any]: The record, its times as ISO strings.
    '''
    return {'session_id': str(row.id), 'user_email': row.user_email,
            'status': row.status.value, 'business_day': row.business_day.isoformat(),
            'opened_at': row.created_at.isoformat(timespec = 'seconds'),
            'opening_cash': row.opening_cash,
            'closed_at': row.closed_at.isoformat(timespec = 'seconds') if row.closed_at else None,
            'closed_by': row.closed_by, 'counted_cash': row.counted_cash, 'note': row.note}


def find_session(
    db: Session,
    owner: str,
    session_id: str
) -> CashSession | None:
    '''
        One till of the shop, or None: another shop's answers the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            session_id (str): The till, as the API names it.

        Returns:
            CashSession | None: The till.
    '''
    if not session_id.isdigit():
        return None
    return db.execute(_of_shop(owner).where(CashSession.id == int(session_id))
                      ).scalar_one_or_none()


def open_sessions(
    db: Session,
    owner: str
) -> list[dict[str, Any]]:
    '''
        The shop's tills still open, oldest first.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            list[dict[str, Any]]: The tills.
    '''
    rows = db.execute(_of_shop(owner).where(CashSession.status == CashSessionStatus.OPEN)
                      .order_by(CashSession.id)).scalars()
    return [session_record(row) for row in rows]


def sessions_between(
    db: Session,
    owner: str,
    date_from: date | None,
    date_to: date | None
) -> list[dict[str, Any]]:
    '''
        The shop's tills of a range of business days, newest first.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            date_from (date | None): First day.
            date_to (date | None): Last day.

        Returns:
            list[dict[str, Any]]: The tills.
    '''
    query = _of_shop(owner).order_by(CashSession.id.desc())
    if date_from:
        query = query.where(CashSession.business_day >= date_from)
    if date_to:
        query = query.where(CashSession.business_day <= date_to)
    return [session_record(row) for row in db.execute(query).scalars()]


def new_session(
    db: Session,
    owner: str,
    user_email: str,
    opening_cash: float
) -> dict[str, Any]:
    '''
        Opens a till at the point of sale the shop sells from.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            user_email (str): Whose shift it is.
            opening_cash (float): The cash counted in the drawer.

        Returns:
            dict[str, Any]: The till.
    '''
    _branch, point = working_point(shop_of(db, owner))
    opened = get_current_time_gmt()
    row = CashSession(point_of_sale_id = point.id, user_email = user_email,
                      business_day = opened.date(), opening_cash = opening_cash,
                      created_at = opened)
    db.add(row)
    db.flush()
    return session_record(row)


def close(
    db: Session,
    row: CashSession,
    closing: dict[str, Any]
) -> dict[str, Any]:
    '''
        Closes a till with what was counted.

        Args:
            db (Session): The database session.
            row (CashSession): The till.
            closing (dict[str, Any]): `closed_at`, `closed_by`, `counted_cash`
                and `note`.

        Returns:
            dict[str, Any]: The till, closed.
    '''
    row.status = CashSessionStatus.CLOSED
    row.closed_at = datetime.fromisoformat(closing['closed_at'])
    row.closed_by, row.counted_cash = closing['closed_by'], closing['counted_cash']
    row.note = closing['note']
    db.flush()
    return session_record(row)


def _of_shop(owner: str) -> Select:
    '''
        Tills whose point of sale belongs to a branch of the shop: the owner
        is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query, to narrow further.
    '''
    return (select(CashSession).join(PointOfSale).join(Branch).join(Shop)
            .where(Shop.owner == owner))


def session_expenses(
    db: Session,
    session_id: str
) -> list[Expense]:
    '''
        Every expense paid from a till, cancelled ones included.

        Args:
            db (Session): The database session.
            session_id (str): The till.

        Returns:
            list[Expense]: In the order they were made.
    '''
    return list(db.execute(select(Expense).where(Expense.cash_session_id == int(session_id))
                           .order_by(Expense.id)).scalars())


def session_refunds(
    db: Session,
    session_id: str
) -> float:
    '''
        The cash a till gave back with the credit notes that stand. A
        cancelled note stops counting by itself; reverting its cancellation
        makes it count again.

        Args:
            db (Session): The database session.
            session_id (str): The till.

        Returns:
            float: Bolivianos refunded in cash.
    '''
    total = db.execute(select(func.coalesce(func.sum(CreditNoteRefund.amount), 0))
                       .join(CreditNote).where(
                           CreditNote.cash_session_id == int(session_id),
                           CreditNote.state != InvoiceState.CANCELLED,
                           CreditNoteRefund.method == PaymentMethod.CASH)).scalar_one()
    return float(total)


def expense_out(row: Expense) -> ExpenseOut:
    '''
        An expense as the API returns it.

        Args:
            row (Expense): The expense.

        Returns:
            ExpenseOut: The expense, with what it paid.
    '''
    return ExpenseOut(
        expense_id = str(row.id), number = f'{row.series}-{row.number:06d}',
        category_id = row.expense_category_id, category_name = row.category.name,
        supplier_id = row.supplier_id, payment_method = row.payment_method,
        amount = float(row.amount), expense_date = row.expense_date,
        cash_session_id = str(row.cash_session_id) if row.cash_session_id else None,
        document_number = row.document_number, description = row.description,
        status = row.status, created_by = row.created_by,
        created_at = stored_time(row.created_at), cancelled_by = row.cancelled_by,
        cancelled_at = stored_time(row.cancelled_at))


# --- payment vouchers -------------------------------------------------------

def vouchers_of_shop(owner: str) -> Select:
    '''
        The payment vouchers of one shop, through the order or the delivery
        their account hangs from: the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query, to narrow further.
    '''
    return (select(PayableInstallment).join(Payable)
            .outerjoin(PurchaseOrder, Payable.purchase_order_id == PurchaseOrder.id)
            .outerjoin(Purchase, Payable.purchase_id == Purchase.id)
            .join(Shop, Shop.id == func.coalesce(PurchaseOrder.shop_id, Purchase.shop_id))
            .where(Shop.owner == owner))


def due_vouchers(
    db: Session,
    owner: str
) -> list[PayableInstallment]:
    '''
        The vouchers in force due today or earlier and not paid, the oldest
        first.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            list[PayableInstallment]: DUE and EXTERNAL ones.
    '''
    return list(db.execute(vouchers_of_shop(owner).where(
        PayableInstallment.status.in_((VoucherStatus.DUE, VoucherStatus.EXTERNAL)),
        PayableInstallment.due_date <= get_current_time_gmt().date())
        .order_by(PayableInstallment.due_date, PayableInstallment.id)).scalars())


def session_vouchers(
    db: Session,
    session_id: str
) -> list[PayableInstallment]:
    '''
        The vouchers paid from a till.

        Args:
            db (Session): The database session.
            session_id (str): The till.

        Returns:
            list[PayableInstallment]: In the order they were made.
    '''
    return list(db.execute(select(PayableInstallment).where(
        PayableInstallment.cash_session_id == int(session_id),
        PayableInstallment.status == VoucherStatus.PAID)
        .order_by(PayableInstallment.id)).scalars())


def back_to_due(
    db: Session,
    owner: str
) -> list[PayableInstallment]:
    '''
        Puts back to DUE the vouchers taken out of it for the day and not
        paid, so they stop the next opening again.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            list[PayableInstallment]: The vouchers DUE again.
    '''
    rows = list(db.execute(vouchers_of_shop(owner).where(
        PayableInstallment.status == VoucherStatus.EXTERNAL)
        .order_by(PayableInstallment.due_date, PayableInstallment.id)).scalars())
    for row in rows:
        row.status = VoucherStatus.DUE
    db.flush()
    return rows


def voucher_out(row: PayableInstallment) -> VoucherOut:
    '''
        A payment voucher as the API returns it.

        Args:
            row (PayableInstallment): The voucher.

        Returns:
            VoucherOut: The voucher, with its supplier and how it was paid.
    '''
    payable = row.payable
    supplier = (payable.purchase_order or payable.purchase).supplier
    pending = row.status in (VoucherStatus.DUE, VoucherStatus.EXTERNAL)
    return VoucherOut(
        payable_id = str(payable.id), number = row.number,
        supplier_id = supplier.id if supplier else None,
        supplier_name = supplier.name if supplier else None, due_date = row.due_date,
        amount = float(row.amount), status = row.status,
        overdue = pending and row.due_date < get_current_time_gmt().date(),
        payment_method = row.payment_method, document_number = row.document_number,
        cash_session_id = str(row.cash_session_id) if row.cash_session_id else None,
        paid_by = row.paid_by, paid_at = stored_time(row.paid_at))
