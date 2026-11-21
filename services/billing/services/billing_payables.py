'''
    Pharmacy billing: the accounts payable.

    A purchase received on credit opens its account with its instalments
    (`billing_purchases.py`). Each payment of an instalment is an expense
    pointing to it (`billing_expenses.py`): in cash it leaves the payer's open
    till. What is owed comes from the instalments and their active expenses,
    so it is never stored; the account is PAID once nothing is owed, and a
    cancelled payment opens it again.
'''
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import Shop
from models.billing_cash import Payable, PayableInstallment
from models.billing_columns import stored_time
from models.billing_inventory import Purchase
from schemas.billing_cash import AccountStatus, MovementStatus
from schemas.billing_payables import (
    PayableError,
    PayableInstallmentOut,
    PayableOut,
    PayablePaymentIn,
    PayablesResponse
)
from services.billing import MONEY_DECIMALS
from services.billing_cash_sessions import expense_out
from services.billing_expenses import ExpenseDraft, ExpensePurpose, active_category, pay_out
from services.billing_purchase_records import purchase_record
from services.billing_shop import shop_of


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
    if supplier_id:
        query = query.where(Purchase.supplier_id == supplier_id)
    if status:
        query = query.where(Payable.status == status)
    items = [_payable_out(db, row) for row in db.execute(query).scalars()]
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
    return _payable_out(db, _payable(db, owner, payable_id))


def pay_installment(
    db: Session,
    owner: str,
    payable_id: str,
    payment: PayablePaymentIn,
    paid_by: str
) -> PayableOut:
    '''
        Pays one instalment, or part of it, with an expense.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            payable_id (str): The account.
            payment (PayablePaymentIn): The instalment, the amount and how.
            paid_by (str): Who pays; in cash, from their open till.

        Returns:
            PayableOut: The account after the payment.

        Raises:
            RegisterNotFoundError: No such account or instalment.
            InvalidInputError: The account is not open, more than the
                instalment owes, an inactive type of expense, a payment on
                credit, no open till or not enough cash in it.
    '''
    payable = _payable(db, owner, payable_id, lock = True)
    if payable.status is not AccountStatus.OPEN:
        raise InvalidInputError(detail = PayableError.PAYABLE_NOT_OPEN.value)
    installment = next((row for row in payable.installments
                        if row.number == payment.installment_number), None)
    if installment is None:
        raise RegisterNotFoundError(detail = PayableError.INSTALLMENT_NOT_FOUND.value)
    owed = round(float(installment.amount) - paid_of(installment), MONEY_DECIMALS)
    if round(payment.amount, MONEY_DECIMALS) > owed:
        raise InvalidInputError(detail = PayableError.PAYMENT_EXCEEDS_BALANCE.value)
    purchase = purchase_record(db, payable.purchase)
    pay_out(db, owner, paid_by, ExpenseDraft(
        payment_method = payment.payment_method, amount = payment.amount,
        purpose = ExpensePurpose(category = active_category(db, shop_of(db, owner),
                                                            payment.category_id),
                                 installment = installment),
        document_number = payment.document_number,
        description = f'{purchase["number"]} #{installment.number}'))
    db.refresh(installment)
    if all(round(float(row.amount) - paid_of(row), MONEY_DECIMALS) <= 0
           for row in payable.installments):
        payable.status = AccountStatus.PAID
    db.flush()

    message = (f'Instalment {installment.number} of account {payable.id} paid by {paid_by} '
               f'for {owner}: {payment.amount}.')
    logger.info(message)
    return _payable_out(db, payable)


def paid_of(installment: PayableInstallment) -> float:
    '''
        What the active expenses paid of an instalment.

        Args:
            installment (PayableInstallment): The instalment.

        Returns:
            float: Bolivianos paid.
    '''
    return sum(float(expense.amount) for expense in installment.expenses
               if expense.status is MovementStatus.ACTIVE)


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
        The accounts payable of one shop: the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query.
    '''
    return (select(Payable).join(Purchase, Payable.purchase_id == Purchase.id)
            .join(Shop, Purchase.shop_id == Shop.id).where(Shop.owner == owner))


def _payable_out(
    db: Session,
    payable: Payable
) -> PayableOut:
    '''
        An account as the API returns it, with what each instalment owes.

        Args:
            db (Session): The database session.
            payable (Payable): The account.

        Returns:
            PayableOut: The account.
    '''
    today = get_current_time_gmt().date()
    parts = []
    for installment in sorted(payable.installments, key = lambda row: row.number):
        paid = round(paid_of(installment), MONEY_DECIMALS)
        balance = round(float(installment.amount) - paid, MONEY_DECIMALS)
        parts.append(PayableInstallmentOut(
            number = installment.number, due_date = installment.due_date,
            amount = float(installment.amount), paid = paid, balance = balance,
            overdue = balance > 0 and installment.due_date < today,
            payments = [expense_out(row) for row in
                        sorted(installment.expenses, key = lambda row: row.id)]))
    purchase = purchase_record(db, payable.purchase)
    amount = round(sum(part.amount for part in parts), MONEY_DECIMALS)
    paid = round(sum(part.paid for part in parts), MONEY_DECIMALS)
    return PayableOut(
        payable_id = str(payable.id), purchase_id = purchase['purchase_id'],
        purchase_number = purchase['number'], supplier_id = purchase['supplier_id'],
        supplier_name = purchase['supplier_name'], status = payable.status, amount = amount,
        paid = paid, balance = round(amount - paid, MONEY_DECIMALS), installments = parts,
        created_at = stored_time(payable.created_at))
