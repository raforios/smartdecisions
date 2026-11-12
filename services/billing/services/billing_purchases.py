'''
    Pharmacy billing: the nota de compra (nota de ingreso).

    What a registered supplier delivered (Rafael, 11-nov-2026: no supplier
    is bought from before it is registered with its NIT). Each line becomes
    one batch, with the cost it came in at and the price it will sell at —
    both set by that purchase, because the next delivery of the same product
    may carry different numbers. The purchase's lines are its lots and its
    total comes from them (`billing_purchase_records.py`).

    Receiving is the mirror of selling and much simpler: nothing can fail for
    lack of stock, so the note and its batches are written straight through.

    A purchase is paid on the spot or on credit (docs/billing/
    modelo_datos_tecnico.md, row 10): on the spot, with an expense pointing
    to it, in cash out of the receiver's open till; on credit, with its
    account payable in instalments, each paid later with an expense. How it
    is paid is checked before anything is received.
'''
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing_cash import Payable, PayableInstallment
from models.billing_inventory import Purchase
from models.billing_records import LotItem
from schemas.billing import (
    BillingError,
    PaymentMethod,
    PurchaseLineOut,
    PurchaseNoteIn,
    PurchaseNoteOut,
    PurchaseNotesResponse
)
from schemas.billing_receivables import ReceivableError
from services.billing_cash import require_cash, require_sale_session
from services.billing_catalog import supplier_of
from services.billing_expenses import ExpenseDraft, ExpensePurpose, pay_out
from services.billing_purchase_orders import order_lines_for
from services.billing_receivables import check_plan
from services.billing_purchase_records import find_purchase, purchase_record, shop_purchases
from services.billing_shop import shop_of, take_purchase_number, working_point
from services.billing_stock import create_lot


def receive_purchase(
    db: Session,
    owner: str,
    note: PurchaseNoteIn,
    created_by: str
) -> PurchaseNoteOut:
    '''
        Records a delivery and puts its batches on the shelf.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            note (PurchaseNoteIn): What arrived.
            created_by (str): Who received it.

        Returns:
            PurchaseNoteOut: The recorded note with the batches it created.

        Raises:
            RegisterNotFoundError: The supplier is not registered, a SKU is
                not in the catalogue, or no such order.
            InvalidInputError: Against an order not confirmed, of another
                supplier, that does not ask for a product or less than arrives;
                on credit without a plan that holds, instalments not on
                credit, or in cash without an open till that holds the total.
    '''
    shop = shop_of(db, owner)
    supplier = supplier_of(db, shop, note.supplier_id)
    order_lines = (order_lines_for(db, owner, (note.purchase_order_id, supplier.id), note.lines)
                   if note.purchase_order_id else [None] * len(note.lines))
    # Before anything is received: a payment that does not hold receives nothing.
    _check_payment(db, owner, note, created_by)
    branch, _point = working_point(shop)
    purchase = Purchase(
        shop_id = shop.id, branch_id = branch.id, supplier_id = supplier.id,
        purchase_order_id = int(note.purchase_order_id) if note.purchase_order_id else None,
        series = shop.purchase_series, number = take_purchase_number(db, owner),
        supplier_invoice_number = note.invoice_number,
        supplier_invoice_date = note.invoice_date, notes = note.notes, created_by = created_by
    )
    db.add(purchase)
    db.flush()
    for line, order_line in zip(note.lines, order_lines, strict = True):
        create_lot(db, owner, LotItem(
            sku = line.sku, unit_cost = line.unit_cost, sale_price = line.sale_price,
            quantity_received = line.quantity, lot_code = line.lot_code,
            expiry_date = line.expiry_date.isoformat() if line.expiry_date else None,
            purchase_id = str(purchase.id), purchase_order_line_id = order_line
        ), created_by)
    db.refresh(purchase)
    stored = purchase_record(db, purchase)
    if note.installments:
        purchase.payable = Payable(installments = [
            PayableInstallment(number = number, due_date = part.due_date, amount = part.amount)
            for number, part in enumerate(note.installments, start = 1)])
        db.flush()
        stored['payable_id'] = str(purchase.payable.id)
    else:
        paid = pay_out(db, owner, created_by, ExpenseDraft(
            payment_method = note.payment_method, amount = stored['total_cost'],
            purpose = ExpensePurpose(purchase = purchase),
            document_number = note.invoice_number, description = stored['number']))
        stored.update(payment_method = note.payment_method.value, expense_id = str(paid.id))

    message = (f'Purchase {stored["number"]} received by {created_by} for {owner}: '
               f'{len(stored["lines"])} batch(es), cost {stored["total_cost"]}.')
    logger.info(message)
    return purchase_out(stored)


def _check_payment(
    db: Session,
    owner: str,
    note: PurchaseNoteIn,
    received_by: str
) -> None:
    '''
        Refuses a purchase whose payment does not hold: on credit it needs
        its plan, adding up to the total; instalments are only for credit;
        in cash, the receiver's open till of today must hold the total.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            note (PurchaseNoteIn): The purchase as it arrived.
            received_by (str): Who receives and pays it.

        Raises:
            InvalidInputError: CREDIT_NEEDS_INSTALLMENTS,
                INSTALLMENTS_WITHOUT_CREDIT, a plan that does not hold, no open
                till or not enough cash in it.
    '''
    total = sum(line.quantity * line.unit_cost for line in note.lines)
    if note.payment_method is PaymentMethod.CREDIT:
        if not note.installments:
            raise InvalidInputError(detail = ReceivableError.CREDIT_NEEDS_INSTALLMENTS.value)
        check_plan(note.installments, total)
        return
    if note.installments:
        raise InvalidInputError(detail = ReceivableError.INSTALLMENTS_WITHOUT_CREDIT.value)
    if note.payment_method is PaymentMethod.CASH:
        require_cash(db, owner, require_sale_session(db, owner, received_by), total)


def get_purchase(
    db: Session,
    owner: str,
    purchase_id: str
) -> PurchaseNoteOut:
    '''
        One delivery note.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            purchase_id (str): Note to read.

        Returns:
            PurchaseNoteOut: The note.

        Raises:
            RegisterNotFoundError: No such note in this pharmacy.
    '''
    stored = find_purchase(db, owner, purchase_id)
    if not stored:
        raise RegisterNotFoundError(detail = BillingError.PURCHASE_NOT_FOUND.value)
    return purchase_out(stored)


def list_purchases(
    db: Session,
    owner: str,
    date_from: str | None = None,
    date_to: str | None = None
) -> PurchaseNotesResponse:
    '''
        The delivery notes of a window, newest first.

        Args:
            db (Session): The database session.
            owner (str): The pharmacy.
            date_from (str | None): First day, ISO date.
            date_to (str | None): Last day, ISO date.

        Returns:
            PurchaseNotesResponse: The notes.
    '''
    items = [purchase_out(row) for row in
             shop_purchases(db, owner, (date_from, date_to), newest_first = True)]
    return PurchaseNotesResponse(items = items, total = len(items))


def purchase_out(stored: dict) -> PurchaseNoteOut:
    '''
        A purchase record as the API returns it.

        Args:
            stored (dict): The purchase record.

        Returns:
            PurchaseNoteOut: The note.
    '''
    return PurchaseNoteOut(**{**stored, 'lines': [PurchaseLineOut(**line)
                                                  for line in stored['lines']]})
