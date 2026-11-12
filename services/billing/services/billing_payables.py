'''
    Pharmacy billing: the accounts payable.

    A purchase received on credit opens its account with its instalments
    (`billing_purchases.py`). Each payment of an instalment is an expense
    pointing to it; what is owed comes from the instalments and their active
    expenses, so it is never stored.
'''
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from core.exceptions import RegisterNotFoundError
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
    PayablesResponse
)
from services.billing import MONEY_DECIMALS
from services.billing_purchase_records import purchase_record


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
    row = None
    if str(payable_id).isdigit():
        row = db.execute(_of_shop(owner).where(Payable.id == int(payable_id))
                         ).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = PayableError.PAYABLE_NOT_FOUND.value)
    return _payable_out(db, row)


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
            overdue = balance > 0 and installment.due_date < today))
    purchase = purchase_record(db, payable.purchase)
    amount = round(sum(part.amount for part in parts), MONEY_DECIMALS)
    paid = round(sum(part.paid for part in parts), MONEY_DECIMALS)
    return PayableOut(
        payable_id = str(payable.id), purchase_id = purchase['purchase_id'],
        purchase_number = purchase['number'], supplier_id = purchase['supplier_id'],
        supplier_name = purchase['supplier_name'], status = payable.status, amount = amount,
        paid = paid, balance = round(amount - paid, MONEY_DECIMALS), installments = parts,
        created_at = stored_time(payable.created_at))
