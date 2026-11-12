'''
    Pharmacy billing: sales on the relational model, read and written as the
    record every service of the sale still speaks — the sale with its lines,
    payments, invoice and credit notes in one dictionary.

    Reading rebuilds the record exactly as it was issued: each unit is the
    movement of the stock card it left with, at the price of that moment, so
    amounts, costs and the main payment method are recalculated with the same
    rounding the sale used. Writing turns the record back into rows: a sale,
    an invoice or a credit note not yet stored gets its row and its id; one
    already stored gets its fields updated.

    The services move to the model one by one; this module goes away with
    the last of them.
'''
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.utils import get_current_time_gmt, load_parameters
from models.billing import Cufd, PointOfSale, Shop
from models.billing_catalog import Product
from models.billing_columns import stored_time
from models.billing_inventory import InventoryMovement, Lot
from models.billing_sales import (
    CreditNote,
    CreditNoteAllocation,
    CreditNoteLine,
    CreditNoteRefund,
    Invoice,
    InvoiceMessage,
    Sale,
    SaleAllocation,
    SaleLine,
    SalePayment
)
from models.billing_siat import Cafc, ManualContingency, SiatPackage
from models.billing_tables import CashMovementRow
from schemas.billing import Buyer, PaymentMethod, SaleStatus
from schemas.billing_cash import ExpenseType, MovementStatus
from schemas.billing_manual import ManualContingencyStatus
from schemas.billing_siat import InvoiceState, SiatMessageKind
from services.billing_receivable_records import follow_sale, take_off
from services.billing_shop import shop_of, working_point
from services.billing_siat import sin_qr_url

# The SIAT's own stamp: local time, milliseconds, no zone.
SIAT_STAMP = '%Y-%m-%dT%H:%M:%S.%f'

# The decimals of every amount the shop records: the line amounts are rebuilt
# with them.
MONEY_DECIMALS: int = load_parameters({'BILLING_AMOUNT_DECIMALS': int})[
    'BILLING_AMOUNT_DECIMALS']

# Fields of an invoice stored as they are.
INVOICE_FIELDS = ('number', 'cuf', 'legend', 'reception_code', 'siat_state',
                  'cancellation_reason', 'emission_type', 'cancelled_at_sin', 'reverted_by')
# Fields of a credit note stored as they are.
NOTE_FIELDS = ('number', 'cuf', 'reception_code', 'siat_state', 'amount_returned', 'tax_credit',
               'cancellation_reason', 'cancelled_by', 'reverted_by', 'created_by')


def find_sale(
    db: Session,
    owner: str,
    sale_id: str
) -> dict[str, Any] | None:
    '''
        One sale of the shop as a record, or None.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale, as the API names it.

        Returns:
            dict[str, Any] | None: The record.
    '''
    sale = _sale_of(db, owner, sale_id)
    return sale_record(db, owner, sale) if sale else None


def sales_between(
    db: Session,
    owner: str,
    window: dict[str, str] | None = None,
    newest_first: bool = False
) -> list[dict[str, Any]]:
    '''
        The shop's sales issued in a window, as records.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            window (dict[str, str] | None): `from` and `to`, ISO dates or
                moments; either may be missing.
            newest_first (bool): Last first when True.

        Returns:
            list[dict[str, Any]]: The records.
    '''
    shop = shop_of(db, owner)
    query = select(Sale).where(Sale.shop_id == shop.id)
    window = window or {}
    if window.get('from'):
        query = query.where(Sale.created_at >= _bound(window['from'], time.min))
    if window.get('to'):
        query = query.where(Sale.created_at <= _bound(window['to'], time.max))
    query = query.order_by(Sale.id.desc() if newest_first else Sale.id)
    return [sale_record(db, owner, sale) for sale in db.execute(query).scalars()]


def save_sale(
    db: Session,
    owner: str,
    record: dict[str, Any]
) -> dict[str, Any]:
    '''
        Stores a sale record. A sale, an invoice or a credit note not stored
        yet gets its rows, and the record its ids; a stored one is updated.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            record (dict[str, Any]): The sale as the services hold it.

        Returns:
            dict[str, Any]: The same record, with its ids.
    '''
    shop = shop_of(db, owner)
    sale = _sale_of(db, owner, str(record['sale_id']))
    if sale is None:
        sale = _new_sale(db, shop, record)
        record['sale_id'] = str(sale.id)
    sale.status = SaleStatus(record['status'])
    # A buyer corrected to issue a refused invoice again is the sale's customer.
    sale.customer_id = _customer_id(db, shop, record) or sale.customer_id
    sale.cancelled_at = _moment(record.get('cancelled_at'))
    sale.cancelled_by = record.get('cancelled_by')
    if record.get('invoice'):
        _save_invoice(db, shop, sale, record)
    for note in record.get('credit_notes', []):
        _save_note(db, sale, note)
    db.flush()
    follow_sale(db, sale, record.get('installments'))
    record['receivable_id'] = str(sale.receivable.id) if sale.receivable else None
    return record


def sale_record(
    db: Session,
    owner: str,
    sale: Sale
) -> dict[str, Any]:
    '''
        A sale as the services read it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale (Sale): The sale.

        Returns:
            dict[str, Any]: The record.
    '''
    lines = [_line_record(line) for line in sorted(sale.lines, key = lambda one: one.id)]
    payments = [{'method': payment.method.value, 'amount': payment.amount}
                for payment in sorted(sale.payments, key = lambda one: one.id)]
    decimals = MONEY_DECIMALS
    record = {
        'owner': owner, 'sale_id': str(sale.id), 'number': f'{sale.series}-{sale.number:06d}',
        'status': sale.status.value,
        'payment_method': max(payments, key = lambda payment: payment['amount'])['method'],
        'payments': payments, 'lines': lines, 'subtotal': sale.subtotal,
        'discount': sale.discount, 'total': sale.total,
        'cost': round(sum(line['cost'] for line in lines), decimals),
        'created_by': sale.created_by, 'created_at': stored_time(sale.created_at),
        'buyer': _buyer(sale), 'notes': sale.notes, 'card_number': sale.card_number,
        'cancelled_at': stored_time(sale.cancelled_at), 'cancelled_by': sale.cancelled_by,
        'cash_session_id': str(sale.cash_session_id) if sale.cash_session_id else None,
        'invoice': None, 'invoice_xml': None,
        'receivable_id': str(sale.receivable.id) if sale.receivable else None,
        'credit_notes': [_note_record(db, sale, note)
                         for note in sorted(sale.credit_notes, key = lambda one: one.id)]
    }
    if sale.invoice is not None:
        record['invoice'] = _invoice_record(db, owner, sale)
        record['invoice_xml'] = sale.invoice.xml
    return record


def _new_sale(
    db: Session,
    shop: Shop,
    record: dict[str, Any]
) -> Sale:
    '''
        The rows of a sale not stored yet: the sale, its lines with the
        movement each unit left with, and its payments.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            record (dict[str, Any]): The sale.

        Returns:
            Sale: The new sale.
    '''
    series, number = record['number'].rsplit('-', 1)
    _branch, point = working_point(shop)
    products = {product.sku: product.id for product in db.execute(
        select(Product).where(Product.shop_id == shop.id)).scalars()}
    sale = Sale(
        shop_id = shop.id, point_of_sale_id = point.id, series = series, number = int(number),
        status = SaleStatus(record['status']), customer_id = _customer_id(db, shop, record),
        cash_session_id = int(record['cash_session_id']) if record.get('cash_session_id') else None,
        sold_by = record.get('sold_by') or record['created_by'], subtotal = record['subtotal'],
        discount = record['discount'], total = record['total'],
        card_number = record.get('card_number'), notes = record.get('notes'),
        created_by = record['created_by'], created_at = _moment(record['created_at']),
        payments = [SalePayment(method = PaymentMethod(payment['method']),
                                amount = payment['amount'])
                    for payment in record.get('payments', [])],
        lines = [SaleLine(product_id = products[line['sku']], description = line['description'],
                          quantity = line['quantity'], subtotal = line['subtotal'],
                          discount = line['discount'], total = line['total'],
                          allocations = [SaleAllocation(movement_id = allocation['movement_id'],
                                                        unit_price = allocation['unit_price'])
                                         for allocation in line['allocations']])
                 for line in record['lines']]
    )
    db.add(sale)
    db.flush()
    return sale


def _customer_id(
    db: Session,
    shop: Shop,
    record: dict[str, Any]
) -> int | None:
    '''
        The customer a sale names, registered by its NIT or CI when it is
        not yet (step 6 of the shop's flow); None at the counter.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            record (dict[str, Any]): The sale.

        Returns:
            int | None: The customer.
    '''
    buyer = Buyer(**(record.get('buyer') or {}))
    if not (buyer.document or '').strip():
        return None
    # Imported here: the customers module reads sales through this one.
    from services.billing_customers import (  # pylint: disable=import-outside-toplevel
        customer_row,
        remember_customer
    )
    remember_customer(db, shop.owner, buyer, record['created_by'])
    return customer_row(db, shop, buyer.document).id


def _save_invoice(
    db: Session,
    shop: Shop,
    sale: Sale,
    record: dict[str, Any]
) -> None:
    '''
        The invoice of a sale, created or updated from the record.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            sale (Sale): Its sale.
            record (dict[str, Any]): The sale, with its invoice.
    '''
    data = record['invoice']
    invoice = sale.invoice
    if invoice is None:
        invoice = Invoice(sale = sale)
        db.add(invoice)
    for field in INVOICE_FIELDS:
        setattr(invoice, field, data.get(field))
    invoice.state = InvoiceState(data['state'])
    invoice.cancelled_at_sin = bool(data.get('cancelled_at_sin'))
    invoice.issued_at = _stamp(data.get('issued_at'))
    invoice.reverted_at = _moment(data.get('reverted_at'))
    invoice.emailed_at = _moment(data.get('emailed_at'))
    invoice.xml = record.get('invoice_xml')
    buyer = Buyer(**(record.get('buyer') or {}))
    invoice.buyer_name, invoice.buyer_document = buyer.name, buyer.document
    invoice.buyer_document_type = buyer.document_type
    invoice.cufd_id = _cufd_id(db, sale.point_of_sale_id, data)
    invoice.package_id = _package_id(db, sale.point_of_sale_id, data.get('package_reception_code'))
    invoice.manual_contingency_id = _manual_id(db, shop, data.get('cafc'),
                                               invoice.manual_contingency_id)
    for kind, key in ((SiatMessageKind.OBSERVATION, 'observations'),
                      (SiatMessageKind.REJECTION, 'rejections')):
        known = [message.message for message in invoice.messages if message.kind == kind]
        invoice.messages.extend(InvoiceMessage(kind = kind, message = text)
                                for text in data.get(key, []) if text not in known)


def _save_note(
    db: Session,
    sale: Sale,
    data: dict[str, Any]
) -> None:
    '''
        A credit note of a sale, created or updated from its record; a new
        one gets its id in the record.

        Args:
            db (Session): The database session.
            sale (Sale): Its sale.
            data (dict[str, Any]): The credit note.
    '''
    note_id = str(data['credit_note_id'])
    note = next((one for one in sale.credit_notes if note_id.isdigit()
                 and one.id == int(note_id)), None)
    new = note is None
    if new:
        note = _new_note(sale, data)
        db.add(note)
    for field in NOTE_FIELDS:
        setattr(note, field, data.get(field))
    note.state = InvoiceState(data['state'])
    note.issued_at = _stamp(data.get('issued_at'))
    note.cufd_id = _cufd_id(db, note.point_of_sale_id, data)
    note.xml = data.get('xml')
    note.emailed_at = _moment(data.get('emailed_at'))
    note.cancelled_at = _moment(data.get('cancelled_at'))
    note.reverted_at = _moment(data.get('reverted_at'))
    db.flush()
    on_credit = sum(refund.amount for refund in note.refunds
                    if refund.method is PaymentMethod.CREDIT)
    if new and on_credit:
        take_off(db, note, on_credit)
    data['credit_note_id'] = str(note.id)


def _new_note(
    sale: Sale,
    data: dict[str, Any]
) -> CreditNote:
    '''
        The rows of a credit note not stored yet: its lines, each pointing to
        the line of the sale it returns and with the movement each unit came
        back with, and its refunds.

        Args:
            sale (Sale): Its sale.
            data (dict[str, Any]): The credit note.

        Returns:
            CreditNote: The new credit note.
    '''
    by_sku = {_line_record(line)['sku']: line for line in sale.lines}
    note = CreditNote(
        sale = sale, point_of_sale_id = sale.point_of_sale_id,
        cash_session_id = (int(data['refund_session_id']) if data.get('refund_session_id')
                           else None),
        created_at = _moment(data.get('created_at')) or get_current_time_gmt(),
        refunds = [CreditNoteRefund(method = PaymentMethod(refund['method']),
                                    amount = refund['amount'])
                   for refund in data.get('refunds', [])],
        lines = [CreditNoteLine(
            sale_line_id = by_sku[line['sku']].id, quantity = line['quantity'],
            discount = line.get('discount', 0), total = line['total'],
            allocations = [CreditNoteAllocation(
                sale_allocation_id = _sale_allocation_id(by_sku[line['sku']], allocation),
                movement_id = allocation['movement_id'])
                for allocation in line['allocations']])
            for line in data['lines']]
    )
    return note


def _sale_allocation_id(
    line: SaleLine,
    allocation: dict[str, Any]
) -> int:
    '''
        The allocation of the sale a returned unit came from: the one that
        took it from the same lot.

        Args:
            line (SaleLine): The line of the sale.
            allocation (dict[str, Any]): The returned units, with their lot.

        Returns:
            int: The allocation.
    '''
    return next(one.id for one in line.allocations
                if str(one.movement.lot_id) == str(allocation['lot_id']))


def _line_record(line: SaleLine) -> dict[str, Any]:
    '''
        A line of a sale as the services read it, its units from the stock
        card.

        Args:
            line (SaleLine): The line.

        Returns:
            dict[str, Any]: The line.
    '''
    decimals = MONEY_DECIMALS
    allocations = [_allocation_record(one.movement, one.unit_price, -one.movement.quantity)
                   for one in sorted(line.allocations, key = lambda one: one.id)]
    sku = line.allocations[0].movement.lot.product.sku if line.allocations else None
    return {'sku': sku, 'description': line.description, 'quantity': line.quantity,
            'discount': line.discount, 'allocations': allocations,
            'subtotal': line.subtotal, 'total': line.total,
            'cost': round(sum(one['quantity'] * one['unit_cost'] for one in allocations),
                          decimals)}


def _allocation_record(
    movement: InventoryMovement,
    unit_price: float,
    quantity: float
) -> dict[str, Any]:
    '''
        Units of one lot as a sale or a credit note reads them.

        Args:
            movement (InventoryMovement): Their movement on the stock card.
            unit_price (float): The price of that moment.
            quantity (float): The units.

        Returns:
            dict[str, Any]: The allocation.
    '''
    lot: Lot = movement.lot
    return {'lot_id': str(lot.id), 'lot_code': lot.lot_code,
            'expiry_date': lot.expiry_date.isoformat() if lot.expiry_date else None,
            'quantity': quantity, 'unit_price': unit_price, 'unit_cost': lot.unit_cost,
            'amount': round(quantity * unit_price, MONEY_DECIMALS), 'movement_id': movement.id}


def _invoice_record(
    db: Session,
    owner: str,
    sale: Sale
) -> dict[str, Any]:
    '''
        The invoice of a sale as the services read it: its address from its
        CUFD, its branch and point of sale from the sale, its QR from its CUF.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale (Sale): The sale.

        Returns:
            dict[str, Any]: The invoice.
    '''
    invoice = sale.invoice
    point = db.get(PointOfSale, sale.point_of_sale_id)
    data = {field: getattr(invoice, field) for field in INVOICE_FIELDS}
    data.update(
        state = invoice.state.value, cufd = invoice.cufd.code if invoice.cufd else None,
        address = invoice.cufd.address if invoice.cufd else None,
        issued_at = _siat(invoice.issued_at), branch = point.branch.sin_code,
        point_of_sale = point.sin_code, qr_url = _qr(db, owner, invoice.cuf, invoice.number),
        package_reception_code = invoice.package.reception_code if invoice.package_id else None,
        observations = [message.message for message in invoice.messages
                        if message.kind == SiatMessageKind.OBSERVATION],
        rejections = [message.message for message in invoice.messages
                      if message.kind == SiatMessageKind.REJECTION
                      and invoice.state is InvoiceState.REJECTED],
        emailed_at = stored_time(invoice.emailed_at),
        cafc = invoice.manual_contingency.cafc.code if invoice.manual_contingency_id else None,
        reverted_at = stored_time(invoice.reverted_at)
    )
    return data


def _note_record(
    db: Session,
    sale: Sale,
    note: CreditNote
) -> dict[str, Any]:
    '''
        A credit note as the services read it.

        Args:
            db (Session): The database session.
            sale (Sale): Its sale.
            note (CreditNote): The credit note.

        Returns:
            dict[str, Any]: The credit note, with its XML.
    '''
    lines = []
    for line in sorted(note.lines, key = lambda one: one.id):
        sold = db.get(SaleLine, line.sale_line_id)
        allocations = [_allocation_record(one.movement, one.sale_allocation.unit_price,
                                          one.movement.quantity)
                       for one in sorted(line.allocations, key = lambda one: one.id)]
        lines.append({'sku': _line_record(sold)['sku'], 'description': sold.description,
                      'quantity': line.quantity, 'discount': line.discount,
                      'total': line.total, 'allocations': allocations})
    data = {field: getattr(note, field) for field in NOTE_FIELDS}
    data.update(
        credit_note_id = str(note.id), sale_id = str(sale.id), state = note.state.value,
        cufd = note.cufd.code if note.cufd else None, issued_at = _siat(note.issued_at),
        qr_url = _qr(db, None, note.cuf, note.number, sale.shop_id), lines = lines,
        refunds = [{'method': refund.method.value, 'amount': refund.amount}
                   for refund in sorted(note.refunds, key = lambda one: one.id)],
        created_at = stored_time(note.created_at),
        refund_session_id = str(note.cash_session_id) if note.cash_session_id else None,
        refund_movement_id = _refund_movement(db, note, sale),
        cancelled_at = stored_time(note.cancelled_at), emailed_at = stored_time(note.emailed_at),
        reverted_at = stored_time(note.reverted_at), xml = note.xml
    )
    return data


def _refund_movement(
    db: Session,
    note: CreditNote,
    sale: Sale
) -> str | None:
    '''
        The till movement that paid a credit note's cash back, while tills
        still keep their movements: the active refund of its till for its
        sale and amount.

        Args:
            db (Session): The database session.
            note (CreditNote): The credit note.
            sale (Sale): Its sale.

        Returns:
            str | None: The movement id, or None when nothing went back in cash.
    '''
    if not note.cash_session_id:
        return None
    cash = sum(refund.amount for refund in note.refunds if refund.method == PaymentMethod.CASH)
    # The till's movements are still on their legacy table until the cash
    # close moves them (step 7).
    movements = db.execute(select(CashMovementRow).where(
        CashMovementRow.owner == db.get(Shop, sale.shop_id).owner,
        CashMovementRow.session_id == note.cash_session_id,
        CashMovementRow.expense_type == ExpenseType.REFUND.value,
        CashMovementRow.concept == f'{sale.series}-{sale.number:06d}'
    ).order_by(CashMovementRow.movement_id)).scalars()
    found = [movement for movement in movements if float(movement.amount) == float(cash)
             and (movement.status == MovementStatus.ACTIVE.value or note.cancelled_at)]
    return found[-1].movement_id if found else None


def _buyer(sale: Sale) -> dict[str, Any]:
    '''
        Who a sale names: as invoiced when it has an invoice, as the customer
        master says otherwise.

        Args:
            sale (Sale): The sale.

        Returns:
            dict[str, Any]: The buyer.
    '''
    if sale.invoice is not None and sale.invoice.buyer_document:
        customer = sale.customer
        return {'name': sale.invoice.buyer_name, 'document': sale.invoice.buyer_document,
                'document_type': sale.invoice.buyer_document_type,
                'email': customer.email if customer else None}
    if sale.customer is not None:
        return {'name': sale.customer.name, 'document': sale.customer.document,
                'document_type': sale.customer.document_type, 'email': sale.customer.email}
    return {}


def _cufd_id(
    db: Session,
    point_id: int,
    data: dict[str, Any]
) -> int | None:
    '''
        The CUFD a document was issued with, among those its point of sale
        got; kept now if it was not (the document carries its address).

        Args:
            db (Session): The database session.
            point_id (int): The point of sale.
            data (dict[str, Any]): The invoice or credit note.

        Returns:
            int | None: The CUFD, or None when the document has none yet.
    '''
    if not data.get('cufd'):
        return None
    found = db.execute(select(Cufd).where(Cufd.point_of_sale_id == point_id,
                                          Cufd.code == data['cufd'])
                       .order_by(Cufd.id.desc())).scalars().first()
    if found is None:
        found = Cufd(point_of_sale_id = point_id, code = data['cufd'],
                     control_code = data.get('control_code') or '',
                     address = data.get('address') or '',
                     valid_until = get_current_time_gmt())
        db.add(found)
        db.flush()
    return found.id


def _package_id(
    db: Session,
    point_id: int,
    reception_code: str | None
) -> int | None:
    '''
        The package of offline invoices a document travelled in.

        Args:
            db (Session): The database session.
            point_id (int): The point of sale.
            reception_code (str | None): What the SIN gave the package.

        Returns:
            int | None: The package, or None.
    '''
    if not reception_code:
        return None
    package = db.execute(select(SiatPackage).where(
        SiatPackage.reception_code == reception_code)).scalar_one_or_none()
    if package is None:
        package = SiatPackage(point_of_sale_id = point_id, reception_code = reception_code)
        db.add(package)
        db.flush()
    return package.id


def _manual_id(
    db: Session,
    shop: Shop,
    cafc: str | None,
    current: int | None
) -> int | None:
    '''
        The manual contingency a transcribed paper invoice belongs to: the
        one still open under its CAFC when it was transcribed.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            cafc (str | None): The CAFC the paper carries.
            current (int | None): The one it already points to.

        Returns:
            int | None: The manual contingency, or None.
    '''
    if current or not cafc:
        return current
    found = db.execute(select(ManualContingency).join(Cafc).where(
        Cafc.shop_id == shop.id, Cafc.code == cafc,
        ManualContingency.status == ManualContingencyStatus.OPEN)
        .order_by(ManualContingency.id.desc())).scalars().first()
    return found.id if found else None


def _sale_of(
    db: Session,
    owner: str,
    sale_id: str
) -> Sale | None:
    '''
        One sale of the shop, or None: another shop's answers the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale, as the API names it.

        Returns:
            Sale | None: The sale.
    '''
    if not sale_id.isdigit():
        return None
    return db.execute(select(Sale).join(Shop, Sale.shop_id == Shop.id).where(
        Shop.owner == owner, Sale.id == int(sale_id))).scalar_one_or_none()


def _qr(
    db: Session,
    owner: str | None,
    cuf: str | None,
    number: int | None,
    shop_id: int | None = None
) -> str | None:
    '''
        The link a document's QR carries, from its issuer's NIT and its CUF.

        Args:
            db (Session): The database session.
            owner (str | None): The shop, or None when `shop_id` names it.
            cuf (str | None): The document's CUF.
            number (int | None): Its number.
            shop_id (int | None): The shop, when the owner is not at hand.

        Returns:
            str | None: The URL, or None before the document has a CUF.
    '''
    if not cuf or number is None:
        return None
    shop = shop_of(db, owner) if owner else db.get(Shop, shop_id)
    return sin_qr_url(shop.invoice_settings.nit, cuf, number)


def _bound(
    value: str,
    edge: time
) -> datetime:
    '''
        A window's edge as a moment: a bare day spans the whole day.

        Args:
            value (str): ISO date or moment.
            edge (time): Where in the day a bare date falls.

        Returns:
            datetime: The moment, in the service's zone.
    '''
    value = value.rstrip('￿')
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), edge,
                                tzinfo = get_current_time_gmt().tzinfo)
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo = get_current_time_gmt().tzinfo)


def _moment(value: str | None) -> datetime | None:
    '''
        An ISO moment of a record, or None.

        Args:
            value (str | None): As the record carries it.

        Returns:
            datetime | None: The moment.
    '''
    return datetime.fromisoformat(value) if value else None


def _stamp(value: str | None) -> datetime | None:
    '''
        A SIAT stamp of a document, as a moment in the service's zone.

        Args:
            value (str | None): As the XML carries it.

        Returns:
            datetime | None: The moment.
    '''
    if not value:
        return None
    return datetime.strptime(value, SIAT_STAMP).replace(tzinfo = get_current_time_gmt().tzinfo)


def _siat(moment: datetime | None) -> str | None:
    '''
        A stored moment as the SIAT stamps it.

        Args:
            moment (datetime | None): As the column returns it.

        Returns:
            str | None: The stamp, with milliseconds.
    '''
    if moment is None:
        return None
    local = datetime.fromisoformat(stored_time(moment)).astimezone(get_current_time_gmt().tzinfo)
    return local.strftime('%Y-%m-%dT%H:%M:%S.') + f'{local.microsecond // 1000:03d}'
