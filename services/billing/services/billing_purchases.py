'''
    Pharmacy billing: the nota de compra (nota de ingreso).

    What a registered supplier delivered (no supplier is bought from before it
    is registered with its NIT). Each line becomes one batch, with the cost it
    came in at and the price it will sell at — both set by that purchase,
    because the next delivery of the same product may carry different numbers.
    The purchase's lines are its lots and its total comes from them
    (`billing_purchase_records.py`).

    Receiving is the mirror of selling and much simpler: nothing can fail for
    lack of stock, so the note and its batches are written straight through.

    A purchase is paid with the vouchers of its account payable
    (`billing_payables.py`). Against an order, the order's plan rules: on
    the spot, the delivery pays its voucher, in cash out of the receiver's
    open till, closed with the supplier's invoice; on credit, its vouchers
    come into force once the order closes with everything received. Without
    an order, the delivery brings its plan: paid on the spot the same way,
    or on credit with its instalments in force at once. How it is paid is
    checked before anything is received.
'''
from datetime import date

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.billing_cash import Payable, PayableInstallment
from models.billing_inventory import Purchase, PurchaseOrder
from models.billing_records import LotItem
from schemas.billing import (
    BillingError,
    PaymentMethod,
    PurchaseLineOut,
    PurchaseNoteIn,
    PurchaseNoteOut,
    PurchaseNotesResponse
)
from schemas.billing_cash import AccountStatus, VoucherStatus
from schemas.billing_payables import PayableError
from schemas.billing_purchase_orders import PurchaseOrderError
from schemas.billing_receivables import ReceivableError
from services.billing import MONEY_DECIMALS
from services.billing_cash import now, require_cash, require_sale_session
from services.billing_catalog import supplier_of
from services.billing_payables import bring_into_force, close_voucher, plan_vouchers
from services.billing_purchase_orders import close_if_received, order_lines_for, order_of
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
                supplier, that does not ask for a product or less than arrives,
                paid otherwise than planned or with instalments of its own;
                no open till; on credit without a plan that holds,
                instalments not on credit, paid on the spot without the
                supplier's invoice, or in cash with not enough in the till.
    '''
    shop = shop_of(db, owner)
    supplier = supplier_of(db, shop, note.supplier_id)
    order = order_of(db, owner, note.purchase_order_id) if note.purchase_order_id else None
    order_lines = (order_lines_for(db, owner, (note.purchase_order_id, supplier.id), note.lines)
                   if order else [None] * len(note.lines))
    # Before anything is received: a payment that does not hold receives nothing.
    _check_payment(db, owner, (note, order), created_by)
    branch = working_point(shop)[0]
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
    _settle(db, owner, (note, order, purchase), created_by)
    stored = purchase_record(db, purchase)

    message = (f'Purchase {stored["number"]} received by {created_by} for {owner}: '
               f'{len(stored["lines"])} batch(es), cost {stored["total_cost"]}.')
    logger.info(message)
    return purchase_out(stored)


def _check_payment(
    db: Session,
    owner: str,
    receipt: tuple[PurchaseNoteIn, PurchaseOrder | None],
    received_by: str
) -> None:
    '''
        Refuses a purchase whose payment does not hold. Nothing is received
        without the receiver's open till of today. Against an order it is
        paid as the order planned, without a plan of its own; without one,
        on credit it needs its plan, adding up to the total, and instalments
        are only for credit. Paid on the spot it needs the supplier's invoice
        or receipt and, in cash, the till must hold the total.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receipt (tuple[PurchaseNoteIn, PurchaseOrder | None]): The
                purchase as it arrived, and its order.
            received_by (str): Who receives and pays it.

        Raises:
            InvalidInputError: No open till, ORDER_HAS_ITS_PLAN,
                ORDER_PAYMENT_MISMATCH, CREDIT_NEEDS_INSTALLMENTS,
                INSTALLMENTS_WITHOUT_CREDIT, a plan that does not hold,
                VOUCHER_NEEDS_DOCUMENT or not enough cash in the till.
    '''
    note, order = receipt
    session_id = require_sale_session(db, owner, received_by)
    total = sum(line.quantity * line.unit_cost for line in note.lines)
    on_credit = note.payment_method is PaymentMethod.CREDIT
    if order is not None:
        if note.installments:
            raise InvalidInputError(detail = PurchaseOrderError.ORDER_HAS_ITS_PLAN.value)
        if order.payable.on_credit != on_credit:
            raise InvalidInputError(detail = PurchaseOrderError.ORDER_PAYMENT_MISMATCH.value)
    elif on_credit:
        if not note.installments:
            raise InvalidInputError(detail = ReceivableError.CREDIT_NEEDS_INSTALLMENTS.value)
        check_plan(note.installments, total)
    elif note.installments:
        raise InvalidInputError(detail = ReceivableError.INSTALLMENTS_WITHOUT_CREDIT.value)
    if on_credit:
        return
    if not (note.invoice_number or note.receipt_number):
        raise InvalidInputError(detail = PayableError.VOUCHER_NEEDS_DOCUMENT.value)
    if note.payment_method is PaymentMethod.CASH:
        require_cash(db, owner, session_id, total)


def _settle(
    db: Session,
    owner: str,
    receipt: tuple[PurchaseNoteIn, PurchaseOrder | None, Purchase],
    received_by: str
) -> None:
    '''
        Pays or plans a delivery just received. Against an order, the order
        closes once everything arrived; on credit its vouchers come into
        force then, and on the spot the delivery pays its planned voucher (a
        later delivery of the same order, a voucher of its own). Without an
        order, the delivery opens its own account: its instalments in force,
        or its voucher paid.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            receipt (tuple[PurchaseNoteIn, PurchaseOrder | None, Purchase]):
                The purchase as it arrived, its order and the delivery written.
            received_by (str): Who receives and pays it.
    '''
    note, order, purchase = receipt
    today: date = now().date()
    if order is not None:
        payable = order.payable
        if close_if_received(db, order) and payable.on_credit:
            bring_into_force(payable)
        if payable.on_credit:
            return
        voucher = next((row for row in sorted(payable.installments, key = lambda row: row.number)
                        if row.status is VoucherStatus.SCHEDULED), None)
    else:
        payable = Payable(purchase = purchase,
                          on_credit = note.payment_method is PaymentMethod.CREDIT)
        db.add(payable)
        if payable.on_credit:
            plan_vouchers(db, payable, note.installments, VoucherStatus.DUE)
            db.flush()
            return
        voucher = None
    if voucher is None:
        voucher = PayableInstallment(number = len(payable.installments) + 1, due_date = today)
        payable.installments.append(voucher)
    payable.status = AccountStatus.OPEN
    voucher.amount = round(sum(line.quantity * line.unit_cost for line in note.lines),
                           MONEY_DECIMALS)
    voucher.purchase = purchase
    close_voucher(db, owner, voucher,
                  (note.payment_method, note.invoice_number or note.receipt_number), received_by)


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
