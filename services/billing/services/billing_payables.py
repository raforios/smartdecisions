'''
    Pharmacy billing: the accounts payable and their payment vouchers.

    A purchase order carries its plan (`billing_purchase_orders.py`): each
    planned payment is a voucher, SCHEDULED until the goods arrive. On the
    spot, the delivery pays it (`billing_purchases.py`); on credit, its
    vouchers come into force (DUE) when the order closes, and a delivery
    without an order brings its own plan. A DUE voucher due today or earlier
    keeps every till from opening until a manager takes it out of DUE for the
    day (EXTERNAL): to leave the cash for whoever attends, or to pay it
    another way. Paid whole within the payer's open till, it is closed with
    the supplier's invoice or receipt number; an EXTERNAL one not paid goes
    back to DUE when the last till closes. Paid, it is never cancelled.
'''
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Shop
from models.billing_cash import Payable, PayableInstallment
from models.billing_columns import stored_time
from models.billing_inventory import Purchase, PurchaseOrder
from schemas.billing import InstallmentIn, PaymentMethod
from schemas.billing_cash import AccountStatus, VoucherStatus
from schemas.billing_payables import (
    DueVouchersResponse,
    PayableError,
    PayableOut,
    PayablesResponse,
    VoucherPayment,
    VoucherRef
)
from services.billing import MONEY_DECIMALS
from services.billing_cash import require_cash, require_sale_session
from services.billing_cash_sessions import due_vouchers, voucher_out

# The vouchers that still owe: in force and not paid.
PENDING = (VoucherStatus.DUE, VoucherStatus.EXTERNAL)


def list_payables(
    db: Session,
    owner: str,
    supplier_id: int | None = None,
    status: AccountStatus | None = None
) -> PayablesResponse:
    '''
        The shop's accounts payable, newest first; one supplier's, what is
        owed to it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            supplier_id (int | None): Only the accounts with this supplier.
            status (AccountStatus | None): Only the accounts in it.

        Returns:
            PayablesResponse: The accounts and what they still owe.
    '''
    query = _of_shop(owner).order_by(Payable.id.desc())
    if status:
        query = query.where(Payable.status == status)
    items = [_payable_out(row) for row in db.execute(query).scalars()]
    if supplier_id:
        items = [item for item in items if item.supplier_id == supplier_id]
    return PayablesResponse(items = items, total = len(items),
                            balance = round(sum(item.balance for item in items),
                                            MONEY_DECIMALS))


def get_payable(
    db: Session,
    owner: str,
    payable_id: str
) -> PayableOut:
    '''
        One account payable.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            payable_id (str): The account.

        Returns:
            PayableOut: The account.

        Raises:
            RegisterNotFoundError: No such account in this shop.
    '''
    return _payable_out(_payable(db, owner, payable_id))


def list_due(
    db: Session,
    owner: str
) -> DueVouchersResponse:
    '''
        What is to be paid today: the vouchers in force due today or earlier
        and not paid. Any of them still DUE keeps the tills from opening.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            DueVouchersResponse: The vouchers, their total and whether they block.
    '''
    rows = due_vouchers(db, owner)
    return DueVouchersResponse(
        items = [voucher_out(row) for row in rows],
        total = round(sum(float(row.amount) for row in rows), MONEY_DECIMALS),
        blocking = any(row.status is VoucherStatus.DUE for row in rows),
        as_of = get_current_time_gmt().date())


def take_out_for_day(
    db: Session,
    owner: str,
    voucher: VoucherRef,
    manager: str
) -> PayableOut:
    '''
        Takes a DUE voucher out of DUE for the day, so the tills open: the
        manager leaves its cash or pays it another way.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            voucher (VoucherRef): The voucher.
            manager (str): Who takes it out.

        Returns:
            PayableOut: The account.

        Raises:
            RegisterNotFoundError: No such account or voucher.
            InvalidInputError: VOUCHER_NOT_DUE.
    '''
    payable = _payable(db, owner, voucher.payable_id, lock = True)
    row = _voucher(payable, voucher.number)
    if row.status is not VoucherStatus.DUE:
        raise InvalidInputError(detail = PayableError.VOUCHER_NOT_DUE.value)
    row.status = VoucherStatus.EXTERNAL
    db.flush()

    message = f'Voucher {payable.id}-{row.number} of {owner} taken out of DUE by {manager}.'
    logger.info(message)
    return _payable_out(payable)


def pay_voucher(
    db: Session,
    owner: str,
    paying: VoucherPayment,
    paid_by: str
) -> PayableOut:
    '''
        Pays a voucher in force whole and closes it with the supplier's
        document; the account is PAID once every voucher is.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            paying (VoucherPayment): The voucher, how it is paid and the document.
            paid_by (str): Who pays; in cash, from their open till.

        Returns:
            PayableOut: The account after the payment.

        Raises:
            RegisterNotFoundError: No such account or voucher.
            InvalidInputError: Not in force or already paid, a payment on
                credit, no open till or not enough cash in it.
    '''
    payable = _payable(db, owner, paying.voucher.payable_id, lock = True)
    row = _voucher(payable, paying.voucher.number)
    if row.status not in PENDING:
        raise InvalidInputError(detail = PayableError.VOUCHER_NOT_DUE.value)
    close_voucher(db, owner, row, (paying.payment.payment_method, paying.payment.document_number),
                  paid_by)

    message = (f'Voucher {payable.id}-{row.number} of {owner} paid by {paid_by}: '
               f'{row.amount} ({row.payment_method.value}).')
    logger.info(message)
    return _payable_out(payable)


def close_voucher(
    db: Session,
    owner: str,
    row: PayableInstallment,
    payment: tuple[PaymentMethod, str | None],
    paid_by: str
) -> None:
    '''
        Records the payment of a voucher within the payer's open till; in
        cash the till must hold it. Its account is PAID once every voucher
        not cancelled is.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            row (PayableInstallment): The voucher, with its final amount.
            payment (tuple[PaymentMethod, str | None]): How, and the
                supplier's invoice or receipt.
            paid_by (str): Who pays.

        Raises:
            InvalidInputError: A payment on credit, no open till or not
                enough cash in it.
    '''
    method, document_number = payment
    if method is PaymentMethod.CREDIT:
        raise InvalidInputError(detail = PayableError.VOUCHER_ON_CREDIT.value)
    session_id = require_sale_session(db, owner, paid_by)
    if method is PaymentMethod.CASH:
        require_cash(db, owner, session_id, float(row.amount))
    row.status, row.payment_method = VoucherStatus.PAID, method
    row.document_number = document_number
    row.cash_session_id, row.paid_by = int(session_id), paid_by
    row.paid_at = get_current_time_gmt()
    payable = row.payable
    if all(one.status in (VoucherStatus.PAID, VoucherStatus.CANCELLED)
           for one in payable.installments):
        payable.status = AccountStatus.PAID
    db.flush()


def plan_vouchers(
    db: Session,
    payable: Payable,
    plan: list[InstallmentIn],
    status: VoucherStatus
) -> None:
    '''
        Replaces an account's vouchers with a plan, numbered in order.

        Args:
            db (Session): The database session.
            payable (Payable): The account.
            plan (list[InstallmentIn]): The payments, in order.
            status (VoucherStatus): SCHEDULED while planned, DUE once in force.
    '''
    payable.installments.clear()
    # The old numbers go before the new ones take them.
    db.flush()
    payable.installments.extend(
        PayableInstallment(number = number, due_date = part.due_date,
                           amount = round(part.amount, MONEY_DECIMALS), status = status)
        for number, part in enumerate(plan, start = 1))


def bring_into_force(payable: Payable) -> None:
    '''
        Puts an account's planned vouchers in force: its goods arrived.

        Args:
            payable (Payable): The account.
    '''
    for row in payable.installments:
        if row.status is VoucherStatus.SCHEDULED:
            row.status = VoucherStatus.DUE


def cancel_plan(payable: Payable) -> None:
    '''
        Cancels what an account still had planned: its order will not come.

        Args:
            payable (Payable): The account.
    '''
    for row in payable.installments:
        if row.status is VoucherStatus.SCHEDULED:
            row.status = VoucherStatus.CANCELLED
    if all(row.status is VoucherStatus.CANCELLED for row in payable.installments):
        payable.status = AccountStatus.CANCELLED
    elif all(row.status in (VoucherStatus.PAID, VoucherStatus.CANCELLED)
             for row in payable.installments):
        payable.status = AccountStatus.PAID


def _voucher(
    payable: Payable,
    number: int
) -> PayableInstallment:
    '''
        One voucher of an account, or VOUCHER_NOT_FOUND.

        Args:
            payable (Payable): The account.
            number (int): Its number in the account.

        Returns:
            PayableInstallment: The voucher.
    '''
    row = next((one for one in payable.installments if one.number == number), None)
    if row is None:
        raise RegisterNotFoundError(detail = PayableError.VOUCHER_NOT_FOUND.value)
    return row


def _payable(
    db: Session,
    owner: str,
    payable_id: str,
    lock: bool = False
) -> Payable:
    '''
        One account of the shop, or PAYABLE_NOT_FOUND: another shop's answers
        the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            payable_id (str): The account, as the API names it.
            lock (bool): Hold the row until the transaction ends.

        Returns:
            Payable: The account.
    '''
    row = None
    if str(payable_id).isdigit():
        query = _of_shop(owner).where(Payable.id == int(payable_id))
        row = db.execute(query.with_for_update() if lock else query
                         ).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = PayableError.PAYABLE_NOT_FOUND.value)
    return row


def _of_shop(owner: str) -> Select:
    '''
        The accounts payable of one shop, through their order or delivery:
        the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query.
    '''
    orders = select(PurchaseOrder.id).join(Shop).where(Shop.owner == owner)
    purchases = select(Purchase.id).join(Shop).where(Shop.owner == owner)
    return select(Payable).where(Payable.purchase_order_id.in_(orders)
                                 | Payable.purchase_id.in_(purchases))


def _payable_out(payable: Payable) -> PayableOut:
    '''
        An account as the API returns it, with its vouchers.

        Args:
            payable (Payable): The account.

        Returns:
            PayableOut: The account.
    '''
    vouchers = [voucher_out(row) for row in sorted(payable.installments,
                                                   key = lambda row: row.number)]
    counted = [row for row in vouchers if row.status is not VoucherStatus.CANCELLED]
    supplier = (payable.purchase_order or payable.purchase).supplier
    return PayableOut(
        payable_id = str(payable.id),
        purchase_order_id = str(payable.purchase_order_id) if payable.purchase_order_id else None,
        purchase_id = str(payable.purchase_id) if payable.purchase_id else None,
        supplier_id = supplier.id if supplier else None,
        supplier_name = supplier.name if supplier else None, on_credit = payable.on_credit,
        status = payable.status,
        amount = round(sum(row.amount for row in counted), MONEY_DECIMALS),
        paid = round(sum(row.amount for row in counted if row.status is VoucherStatus.PAID),
                     MONEY_DECIMALS),
        balance = round(sum(row.amount for row in counted if row.status in PENDING),
                        MONEY_DECIMALS),
        vouchers = vouchers, created_at = stored_time(payable.created_at))
