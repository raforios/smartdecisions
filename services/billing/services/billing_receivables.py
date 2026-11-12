'''
    Pharmacy billing: sales on credit and their collections.

    The part of a sale left to pay later is its CREDIT payment. It needs a
    customer by NIT or CI and a payment plan: instalments in order, none due
    in the past, adding up to that part. Each instalment is collected at the
    collector's open till — the cash enters it — and a collection is
    cancelled only by whoever took it while that till is open, like an
    expense. A sale whose account has collections is not cancelled until
    they are. A return takes off what the sale still owes before anything
    leaves a till.
'''
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Shop
from models.billing_cash import CashSession, Collection, Installment, Receivable
from models.billing_columns import stored_time
from models.billing_sales import Customer, Sale
from schemas.billing import InstallmentIn, Payment, PaymentMethod, SaleNoteIn
from schemas.billing_cash import AccountStatus, CashSessionStatus, MovementStatus
from schemas.billing_receivables import (
    CollectionIn,
    CollectionOut,
    InstallmentOut,
    ReceivableError,
    ReceivableOut,
    ReceivablesResponse
)
from services.billing import MONEY_DECIMALS, stored_payments
from services.billing_cash import require_sale_session
from services.billing_receivable_records import (
    balance_of,
    collected_of,
    owed_of,
    has_collections,
    settle_status
)


def check_credit_plan(
    note: SaleNoteIn,
    payments: list[Payment]
) -> None:
    '''
        Refuses a sale whose part on credit has no valid plan. Called before
        any stock moves.

        Args:
            note (SaleNoteIn): The sale as it arrived.
            payments (list[Payment]): Its resolved payments.

        Raises:
            InvalidInputError: Instalments without a CREDIT part, a CREDIT
                part without a customer or without instalments, instalments
                out of order, due in the past or not adding up to it.
    '''
    credit = sum(payment.amount for payment in payments
                 if payment.method is PaymentMethod.CREDIT)
    plan = note.installments or []
    if not credit:
        if plan:
            raise InvalidInputError(detail = ReceivableError.INSTALLMENTS_WITHOUT_CREDIT.value)
        return
    if not (note.buyer.document or '').strip():
        raise InvalidInputError(detail = ReceivableError.CREDIT_NEEDS_CUSTOMER.value)
    if not plan:
        raise InvalidInputError(detail = ReceivableError.CREDIT_NEEDS_INSTALLMENTS.value)
    check_plan(plan, credit)


def check_plan(
    plan: list[InstallmentIn],
    amount: float
) -> None:
    '''
        Refuses a payment plan out of order, due in the past or not adding up
        to what it pays: the same rule for a sale and a purchase on credit.

        Args:
            plan (list[InstallmentIn]): The instalments, in order.
            amount (float): What they must add up to.

        Raises:
            InvalidInputError: INSTALLMENTS_OUT_OF_ORDER,
                INSTALLMENT_DUE_IN_THE_PAST or INSTALLMENTS_DO_NOT_ADD_UP.
    '''
    dates = [part.due_date for part in plan]
    if dates != sorted(set(dates)):
        raise InvalidInputError(detail = ReceivableError.INSTALLMENTS_OUT_OF_ORDER.value)
    if dates[0] < get_current_time_gmt().date():
        raise InvalidInputError(detail = ReceivableError.INSTALLMENT_DUE_IN_THE_PAST.value)
    planned = round(sum(part.amount for part in plan), MONEY_DECIMALS)
    if planned != round(amount, MONEY_DECIMALS):
        error_msg = f'Instalments add up to {planned} for {amount} on credit.'
        logger.warning(error_msg)
        raise InvalidInputError(detail = ReceivableError.INSTALLMENTS_DO_NOT_ADD_UP.value)


def split_refund(
    db: Session,
    stored: dict[str, Any],
    amount: float
) -> list[Payment]:
    '''
        What a return gives back by each means (Rafael, 11-nov-2026): on a sale
        on credit, first what it still owes is taken off (a CREDIT refund);
        the rest goes back by the means paid at once, in proportion to what
        each paid, the last taking the rounding. A sale paid only on credit
        and already collected gives the excess back in cash, the way the
        collections came into the tills.

        Args:
            db (Session): The database session.
            stored (dict[str, Any]): The sale as stored.
            amount (float): What is returned.

        Returns:
            list[Payment]: One refund per means with something to give back.
    '''
    receivable = (db.get(Receivable, int(stored['receivable_id']))
                  if stored.get('receivable_id') else None)
    on_credit = round(min(amount, max(balance_of(receivable), 0.0)), MONEY_DECIMALS) \
        if receivable is not None else 0.0
    refunds = [Payment(method = PaymentMethod.CREDIT, amount = on_credit)] if on_credit else []
    rest = round(amount - on_credit, MONEY_DECIMALS)
    paid = [part for part in stored_payments(stored)
            if part['method'] != PaymentMethod.CREDIT.value]
    if rest <= 0:
        return refunds
    if not paid:
        return refunds + [Payment(method = PaymentMethod.CASH, amount = rest)]
    whole = sum(part['amount'] for part in paid)
    left = rest
    for index, part in enumerate(paid):
        share = (round(left, MONEY_DECIMALS) if index == len(paid) - 1
                 else round(rest * part['amount'] / whole, MONEY_DECIMALS))
        left -= share
        if share > 0:
            refunds.append(Payment(method = part['method'], amount = share))
    return refunds


def require_no_collections(
    db: Session,
    sale_id: str
) -> None:
    '''
        Refuses to cancel a sale whose account still has collections.

        Args:
            db (Session): The database session.
            sale_id (str): The sale.

        Raises:
            InvalidInputError: SALE_HAS_COLLECTIONS.
    '''
    if str(sale_id).isdigit() and has_collections(db, int(sale_id)):
        raise InvalidInputError(detail = ReceivableError.SALE_HAS_COLLECTIONS.value)


def list_receivables(
    db: Session,
    owner: str,
    document: str | None = None,
    status: AccountStatus | None = None
) -> ReceivablesResponse:
    '''
        The shop's accounts receivable, newest first; one customer's, their
        statement.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            document (str | None): The customer's NIT or CI.
            status (AccountStatus | None): Only the accounts in it.

        Returns:
            ReceivablesResponse: The accounts and what they still owe.
    '''
    query = _of_shop(owner).order_by(Receivable.id.desc())
    if document:
        query = query.join(Customer, Sale.customer_id == Customer.id).where(
            Customer.document == document.strip())
    if status:
        query = query.where(Receivable.status == status)
    items = [_receivable_out(row) for row in db.execute(query).scalars()]
    return ReceivablesResponse(items = items, total = len(items),
                               balance = round(sum(item.balance for item in items),
                                               MONEY_DECIMALS))


def get_receivable(
    db: Session,
    owner: str,
    receivable_id: str
) -> ReceivableOut:
    '''
        One account receivable.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receivable_id (str): The account.

        Returns:
            ReceivableOut: The account.

        Raises:
            RegisterNotFoundError: No such account in this shop.
    '''
    return _receivable_out(_receivable(db, owner, receivable_id))


def collect(
    db: Session,
    owner: str,
    receivable_id: str,
    collection: CollectionIn,
    collected_by: str
) -> ReceivableOut:
    '''
        Collects money for one instalment at the collector's open till.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receivable_id (str): The account.
            collection (CollectionIn): The instalment, the amount and how.
            collected_by (str): Who collects.

        Returns:
            ReceivableOut: The account after the collection.

        Raises:
            RegisterNotFoundError: No such account or instalment.
            InvalidInputError: The account is not open, a collection on
                credit, more than the instalment owes, or no open till.
    '''
    if collection.payment_method is PaymentMethod.CREDIT:
        raise InvalidInputError(detail = ReceivableError.COLLECTION_ON_CREDIT.value)
    receivable = _receivable(db, owner, receivable_id, lock = True)
    if receivable.status is not AccountStatus.OPEN:
        raise InvalidInputError(detail = ReceivableError.RECEIVABLE_NOT_OPEN.value)
    installment = next((row for row in receivable.installments
                        if row.number == collection.installment_number), None)
    if installment is None:
        raise RegisterNotFoundError(detail = ReceivableError.INSTALLMENT_NOT_FOUND.value)
    owed = round(owed_of(installment), MONEY_DECIMALS)
    if round(collection.amount, MONEY_DECIMALS) > owed:
        raise InvalidInputError(detail = ReceivableError.COLLECTION_EXCEEDS_BALANCE.value)
    session_id = require_sale_session(db, owner, collected_by)
    db.add(Collection(installment = installment, cash_session_id = int(session_id),
                      payment_method = collection.payment_method,
                      amount = collection.amount, collected_by = collected_by))
    db.flush()
    settle_status(receivable)
    db.flush()

    message = (f'Instalment {installment.number} of account {receivable.id} collected by '
               f'{collected_by} for {owner}: {collection.amount}.')
    logger.info(message)
    return _receivable_out(receivable)


def cancel_collection(
    db: Session,
    owner: str,
    collection_id: str,
    cancelled_by: str
) -> ReceivableOut:
    '''
        Cancels a collection: it stays on record with who and when, and
        stops counting. Only whoever took it, while its till is open.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            collection_id (str): The collection.
            cancelled_by (str): Who cancels it.

        Returns:
            ReceivableOut: The account after the cancellation.

        Raises:
            RegisterNotFoundError: No such active collection of this user in
                an open till of this shop.
    '''
    row = None
    if str(collection_id).isdigit():
        row = db.execute(
            select(Collection).join(CashSession).join(Installment).join(Receivable)
            .join(Sale).join(Shop, Sale.shop_id == Shop.id)
            .where(Shop.owner == owner, Collection.id == int(collection_id),
                   Collection.status == MovementStatus.ACTIVE,
                   Collection.collected_by == cancelled_by,
                   CashSession.status == CashSessionStatus.OPEN)
            .with_for_update()).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = ReceivableError.COLLECTION_NOT_FOUND.value)
    row.status = MovementStatus.CANCELLED
    row.cancelled_at, row.cancelled_by = get_current_time_gmt(), cancelled_by
    receivable = row.installment.receivable
    settle_status(receivable)
    db.flush()

    message = f'Collection {collection_id} of {owner} cancelled by {cancelled_by}.'
    logger.info(message)
    return _receivable_out(receivable)


def _of_shop(owner: str) -> Select:
    '''
        The accounts receivable of one shop: the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query.
    '''
    return (select(Receivable).join(Sale, Receivable.sale_id == Sale.id)
            .join(Shop, Sale.shop_id == Shop.id).where(Shop.owner == owner))


def _receivable(
    db: Session,
    owner: str,
    receivable_id: str,
    lock: bool = False
) -> Receivable:
    '''
        One account of the shop, or RECEIVABLE_NOT_FOUND: another shop's
        answers the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receivable_id (str): The account.
            lock (bool): Lock its row, to collect.

        Returns:
            Receivable: The account.
    '''
    row = None
    if str(receivable_id).isdigit():
        query = _of_shop(owner).where(Receivable.id == int(receivable_id))
        row = db.execute(query.with_for_update() if lock else query).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = ReceivableError.RECEIVABLE_NOT_FOUND.value)
    return row


def _receivable_out(receivable: Receivable) -> ReceivableOut:
    '''
        An account as the API returns it, with what each instalment owes.

        Args:
            receivable (Receivable): The account.

        Returns:
            ReceivableOut: The account.
    '''
    sale = receivable.sale
    today = get_current_time_gmt().date()
    installments = sorted(receivable.installments, key = lambda row: row.number)
    parts = []
    for installment in installments:
        collected = round(collected_of(installment), MONEY_DECIMALS)
        balance = round(owed_of(installment), MONEY_DECIMALS)
        parts.append(InstallmentOut(number = installment.number, due_date = installment.due_date,
                                    amount = float(installment.amount), collected = collected,
                                    balance = balance,
                                    overdue = balance > 0 and installment.due_date < today))
    collections = [_collection_out(installment.number, row) for installment in installments
                   for row in sorted(installment.collections, key = lambda one: one.id)]
    balance = round(balance_of(receivable), MONEY_DECIMALS)
    financed = round(sum(float(part.amount) for part in installments), MONEY_DECIMALS)
    return ReceivableOut(
        receivable_id = str(receivable.id), sale_id = str(sale.id),
        sale_number = f'{sale.series}-{sale.number:06d}',
        customer_document = sale.customer.document,
        customer_name = sale.customer.name, status = receivable.status,
        financed = financed, collected = round(financed - balance, MONEY_DECIMALS),
        balance = balance, installments = parts, collections = collections,
        created_at = stored_time(receivable.created_at))


def _collection_out(
    number: int,
    row: Collection
) -> CollectionOut:
    '''
        A collection as the API returns it.

        Args:
            number (int): Its instalment's number.
            row (Collection): The collection.

        Returns:
            CollectionOut: The collection.
    '''
    return CollectionOut(
        collection_id = str(row.id), installment_number = number,
        payment_method = row.payment_method, amount = float(row.amount), status = row.status,
        cash_session_id = str(row.cash_session_id) if row.cash_session_id else None,
        collected_by = row.collected_by, created_at = stored_time(row.created_at),
        cancelled_at = stored_time(row.cancelled_at), cancelled_by = row.cancelled_by)
