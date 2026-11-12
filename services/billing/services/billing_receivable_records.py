'''
    Pharmacy billing: the accounts receivable on the relational model.

    A sale with a CREDIT payment opens its account with the instalments it
    came with; the account follows its sale — cancelled with it, open again
    when the cancellation is reverted — and is paid when its instalments are
    collected. What is owed is never stored: it comes from the instalments
    and their active collections. Reading a till's collections lives here
    too, so the till counts the cash collected without knowing the accounts.
    A return of a sale on credit is taken off what it still owes first
    (Rafael, 11-nov-2026).
'''
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.utils import load_parameters
from models.billing_cash import Collection, Installment, InstallmentAdjustment, Receivable
from models.billing_sales import CreditNote, Sale
from schemas.billing import PaymentMethod, SaleStatus
from schemas.billing_cash import AccountStatus, MovementStatus
from schemas.billing_siat import InvoiceState

# The decimals of every amount the shop records.
MONEY_DECIMALS: int = load_parameters({'BILLING_AMOUNT_DECIMALS': int})[
    'BILLING_AMOUNT_DECIMALS']


def follow_sale(
    db: Session,
    sale: Sale,
    installments: list[dict[str, Any]] | None
) -> None:
    '''
        Opens a sale's account receivable when it has none and came with
        instalments, and keeps the account's status with the sale's.

        Args:
            db (Session): The database session.
            sale (Sale): The sale, already stored.
            installments (list[dict[str, Any]] | None): `due_date` and
                `amount` of each, in order, when the sale is on credit.
    '''
    if sale.receivable is None and installments:
        sale.receivable = Receivable(installments = [
            Installment(number = number, due_date = date.fromisoformat(str(part['due_date'])),
                        amount = part['amount'])
            for number, part in enumerate(installments, start = 1)])
        db.add(sale.receivable)
    if sale.receivable is not None:
        settle_status(sale.receivable)
    db.flush()


def settle_status(receivable: Receivable) -> None:
    '''
        The status an account stands at: cancelled with its sale, paid when
        nothing is owed, open otherwise.

        Args:
            receivable (Receivable): The account.
    '''
    if receivable.sale.status is SaleStatus.CANCELLED:
        receivable.status = AccountStatus.CANCELLED
    else:
        receivable.status = (AccountStatus.PAID if balance_of(receivable) <= 0
                             else AccountStatus.OPEN)


def collected_of(installment: Installment) -> float:
    '''
        What the active collections of an instalment add up to.

        Args:
            installment (Installment): The instalment.

        Returns:
            float: Bolivianos collected.
    '''
    return sum(float(collection.amount) for collection in installment.collections
               if collection.status is MovementStatus.ACTIVE)


def adjusted_of(installment: Installment) -> float:
    '''
        What returns took off an instalment, while their notes stand.

        Args:
            installment (Installment): The instalment.

        Returns:
            float: Bolivianos taken off.
    '''
    return sum(float(adjustment.amount) for adjustment in installment.adjustments
               if adjustment.credit_note.state is InvoiceState.ACCEPTED)


def owed_of(installment: Installment) -> float:
    '''
        What an instalment still owes: its amount less what was collected and
        what returns took off.

        Args:
            installment (Installment): The instalment.

        Returns:
            float: Bolivianos owed.
    '''
    return float(installment.amount) - collected_of(installment) - adjusted_of(installment)


def balance_of(receivable: Receivable) -> float:
    '''
        What an account still owes.

        Args:
            receivable (Receivable): The account.

        Returns:
            float: Bolivianos owed.
    '''
    return sum(owed_of(installment) for installment in receivable.installments)


def take_off(
    db: Session,
    note: CreditNote,
    amount: float
) -> None:
    '''
        Takes a return off what its sale still owes, from the last instalment
        backwards.

        Args:
            db (Session): The database session.
            note (CreditNote): The credit note, already stored.
            amount (float): What the return takes off the debt.
    '''
    left = amount
    for installment in sorted(note.sale.receivable.installments,
                              key = lambda row: row.number, reverse = True):
        share = round(min(left, max(owed_of(installment), 0.0)), MONEY_DECIMALS)
        if share > 0:
            db.add(InstallmentAdjustment(installment = installment, credit_note = note,
                                         amount = share))
            left -= share
    db.flush()


def has_collections(
    db: Session,
    sale_id: int
) -> bool:
    '''
        Whether a sale's account has collections that still count: such a
        sale is not cancelled until they are.

        Args:
            db (Session): The database session.
            sale_id (int): The sale.

        Returns:
            bool: True with an active collection.
    '''
    return db.execute(
        select(Collection.id).join(Installment).join(Receivable)
        .where(Receivable.sale_id == sale_id, Collection.status == MovementStatus.ACTIVE)
        .limit(1)).first() is not None


def session_collections(
    db: Session,
    session_id: str
) -> list[tuple[PaymentMethod, float]]:
    '''
        The active collections a till took, as (method, amount).

        Args:
            db (Session): The database session.
            session_id (str): The till.

        Returns:
            list[tuple[PaymentMethod, float]]: One pair per collection.
    '''
    if not str(session_id).isdigit():
        return []
    rows = db.execute(select(Collection).where(
        Collection.cash_session_id == int(session_id),
        Collection.status == MovementStatus.ACTIVE)).scalars()
    return [(row.payment_method, float(row.amount)) for row in rows]
