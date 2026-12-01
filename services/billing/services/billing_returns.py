'''
    Returns of an invoiced sale: the Nota de Crédito-Débito.

    Everything that can refuse a return —a cancelled sale, an invoice the SIN
    does not hold, more units than were sold, a deadline passed, a drawer
    without the cash— refuses it first. Then the return is registered at
    once, as a sale is before its invoice: the units go back to the batches
    they left, last taken first, the money goes back by the means the buyer
    paid with (the cash part leaves the till of whoever gives it back), and
    the note is numbered and built, PENDING. Its sending runs apart
    (`billing_credit_note_submit.py`): the SIN can take longer than a request
    may wait. A note the SIN refuses does not undo the return; it is issued
    again.

    A shop takes returns only with its switch on and within the hours it
    chose after the sale; a sale on credit is not returned.

    A note can be cancelled at the SIN until the ninth of the next month, as
    an invoice can; that undoes the return the other way round.

    The note lives inside its sale (`credit_notes`), next to the invoice it
    adjusts: a sale has few returns and is always read whole.
'''
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterNotFoundError, ServiceUnavailableError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from core.service_parameters import load_parameters
from models.billing_inventory import InventoryMovement
from schemas.billing import (
    BillingError,
    Payment,
    PaymentMethod,
    SaleAllocation,
    SaleLineOut,
    SaleStatus
)
from schemas.billing_returns import (
    CreditNoteCancellation,
    CreditNoteLineOut,
    CreditNoteOut,
    CreditNoteRef,
    CreditNotesResponse,
    ReturnError,
    SaleReturn
)
from schemas.billing_reversals import ReversalError
from schemas.billing_siat import InvoiceQrOut, InvoiceState, SaleInvoice, SiatCatalog
from schemas.billing_inventory import MovementType
from services import billing_siat_client as siat_client
from services.billing import (
    MONEY_DECIMALS,
    buyer_email,
    get_settings,
    new_id,
    now_iso,
    standing_notes,
    stored_payments
)
from services.billing_sale_records import store_sale
from services.billing_cash import (
    require_cash,
    require_sale_session,
    require_till_open
)
from services.billing_credit_note_issue import (
    NoteContent,
    build_note_xml,
    stamp_note,
    tax_credit
)
from services.billing_exchanges import check_shop_policy
from services.billing_payments import split_refund
from services.billing_invoicing import cancellation_deadline, qr_svg
from services.billing_mail import CreditNoteMail, send_credit_note, send_credit_note_cancellation
from services.billing_sales import read_sale, sale_out
from services.billing_shop import shop_of
from services.billing_siat import sin_qr_url
from services.billing_siat_client import InvoiceCancellation
from services.billing_siat_codes import current_codes, emitter_for, get_catalog
from services.billing_stock import StockMove, draw_down, give_back


# The months after its invoice a note is still admitted: fixed by the norm,
# and a parameter because a norm changes.
PARAMETERS = load_parameters({'BILLING_RETURN_DEADLINE_MONTHS': int})



def return_deadline(issued_at: str) -> date:
    '''
        The last day a note can adjust an invoice.

        Args:
            issued_at (str): The invoice's fechaEmision.

        Returns:
            date: The same day, the deadline's months later (the last day of that
                month when it is shorter).
    '''
    issued = date.fromisoformat(issued_at[:10])
    months = issued.month - 1 + PARAMETERS['BILLING_RETURN_DEADLINE_MONTHS']
    year, month = issued.year + months // 12, months % 12 + 1
    following = date(year + month // 12, month % 12 + 1, 1)
    return date(year, month, min(issued.day, (following - date(year, month, 1)).days))


def returned_so_far(stored: dict[str, Any]) -> dict[str, list[SaleAllocation]]:
    '''
        The units already returned, per SKU, by the notes that stand.

        Args:
            stored (dict[str, Any]): The sale as stored.

        Returns:
            dict[str, list[SaleAllocation]]: Allocations returned per SKU.
    '''
    returned: dict[str, list[SaleAllocation]] = {}
    for note in standing_notes(stored):
        for line in note['lines']:
            returned.setdefault(line['sku'], []).extend(
                SaleAllocation(**allocation) for allocation in line['allocations'])
    return returned


def _take_back(
    line: SaleLineOut,
    returned: list[SaleAllocation],
    quantity: float
) -> list[SaleAllocation]:
    '''
        The allocations a returned quantity goes back to: the last batches the
        line took, minus what earlier returns already gave back.

        Args:
            line (SaleLineOut): The sold line.
            returned (list[SaleAllocation]): What earlier notes returned of it.
            quantity (float): Units returned now.

        Returns:
            list[SaleAllocation]: Units per batch, each with its own price.

        Raises:
            InvalidInputError: More units than are left to return.
    '''
    given: dict[str, float] = {}
    for allocation in returned:
        given[allocation.lot_id] = given.get(allocation.lot_id, 0) + allocation.quantity

    taken: list[SaleAllocation] = []
    pending = quantity
    for allocation in reversed(line.allocations):
        # A line takes each batch once, so what was given back of a batch is
        # what was given back of this allocation.
        units = min(max(allocation.quantity - given.get(allocation.lot_id, 0), 0), pending)
        if units <= 0:
            continue
        pending -= units
        taken.append(allocation.model_copy(update = {
            'quantity': units,
            'amount': round(units * allocation.unit_price, MONEY_DECIMALS)
        }))
        if pending <= 0:
            break
    if pending > 0:
        raise InvalidInputError(detail = ReturnError.RETURN_EXCEEDS_SOLD.value)
    return taken


def _returned_lines(
    stored: dict[str, Any],
    request: SaleReturn
) -> list[CreditNoteLineOut]:
    '''
        What comes back, line by line, with its share of each line discount.

        Args:
            stored (dict[str, Any]): The sale as stored.
            request (SaleReturn): What the buyer gives back.

        Returns:
            list[CreditNoteLineOut]: The returned lines.

        Raises:
            InvalidInputError: A SKU the sale did not sell, or more units of it
                than are left to return.
    '''
    sold = {line['sku']: SaleLineOut(**line) for line in stored['lines']}
    returned = returned_so_far(stored)
    lines: list[CreditNoteLineOut] = []
    for wanted in request.body.lines:
        line = sold.get(wanted.sku)
        if line is None:
            raise InvalidInputError(detail = ReturnError.SKU_NOT_IN_SALE.value)
        allocations = _take_back(line, returned.get(wanted.sku, []), wanted.quantity)
        # A SKU repeated in one return counts what its earlier line took.
        returned.setdefault(wanted.sku, []).extend(allocations)
        amount = round(sum(allocation.amount for allocation in allocations), MONEY_DECIMALS)
        discount = round(line.discount * wanted.quantity / line.quantity, MONEY_DECIMALS)
        lines.append(CreditNoteLineOut(
            sku = line.sku, description = line.description, quantity = wanted.quantity,
            discount = discount, total = round(amount - discount, MONEY_DECIMALS),
            allocations = allocations
        ))
    return lines


def net_of_returns(stored: dict[str, Any]) -> dict[str, Any] | None:
    '''
        A sale as if what came back had never been sold: what the buyer kept.

        The sale itself is never edited —its invoice is the legal record—, so
        whoever counts sales (the dashboard) counts this instead. Every note
        that stands counts; a cancelled one gave everything back.

        Args:
            stored (dict[str, Any]): The sale as stored.

        Returns:
            dict[str, Any] | None: A copy with lines, totals and payments
                reduced; None when everything came back.
    '''
    notes = standing_notes(stored)
    if not notes:
        return stored
    back: dict[str, dict[str, float]] = {}
    for note in notes:
        for line in note['lines']:
            row = back.setdefault(line['sku'], {'quantity': 0.0, 'discount': 0.0,
                                                'total': 0.0, 'cost': 0.0})
            row['quantity'] += line['quantity']
            row['discount'] += line['discount']
            row['total'] += line['total']
            row['cost'] += sum(allocation['quantity'] * allocation['unit_cost']
                               for allocation in line['allocations'])
    kept = []
    for line in stored['lines']:
        row = back.get(line['sku'], {'quantity': 0.0, 'discount': 0.0, 'total': 0.0, 'cost': 0.0})
        if line['quantity'] - row['quantity'] <= 0:
            continue
        kept.append({**line, **{key: round(line[key] - row[key], MONEY_DECIMALS)
                                for key in ('quantity', 'discount', 'total', 'cost')},
                     'subtotal': round(line['subtotal'] - row['total'] - row['discount'],
                                       MONEY_DECIMALS)})
    if not kept:
        return None
    refunded: dict[str, float] = {}
    for note in notes:
        for refund in note['refunds']:
            refunded[refund['method']] = refunded.get(refund['method'], 0) + refund['amount']
    payments = [{**part, 'amount': round(part['amount'] - refunded.pop(part['method'], 0),
                                         MONEY_DECIMALS)} for part in stored_payments(stored)]
    return {**stored, 'lines': kept,
            'payments': [part for part in payments if part['amount'] > 0],
            **{key: round(sum(line[key] for line in kept), MONEY_DECIMALS)
               for key in ('subtotal', 'discount', 'total', 'cost')}}


def cash_of(refunds: list[Payment]) -> float:
    '''
        What of a refund goes back in cash, the part that leaves a till.

        Args:
            refunds (list[Payment]): The refund per means.

        Returns:
            float: The cash part.
    '''
    return round(sum(refund.amount for refund in refunds
                     if refund.method is PaymentMethod.CASH), MONEY_DECIMALS)


def _check_returnable(
    db: Session,
    owner: str,
    stored: dict[str, Any] | None
) -> SaleInvoice:
    '''
        The invoice a return adjusts, or why the sale cannot be returned.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any] | None): The sale as stored.

        Returns:
            SaleInvoice: Its invoice.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: The shop takes no returns, cancelled, past the
                shop's window, on credit, never invoiced, an invoice the SIN
                does not hold as accepted, or eighteen months past it.
    '''
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    if stored['status'] != SaleStatus.ISSUED.value:
        raise InvalidInputError(detail = ReturnError.SALE_CANCELLED.value)
    shop = shop_of(db, owner)
    check_shop_policy(stored, (shop.returns_enabled, shop.return_window_hours),
                      (ReturnError.RETURNS_DISABLED, ReturnError.RETURN_WINDOW_PASSED,
                       ReturnError.RETURN_ON_CREDIT_SALE))
    if not stored.get('invoice'):
        raise InvalidInputError(detail = BillingError.SALE_NOT_INVOICED.value)
    invoice = SaleInvoice(**stored['invoice'])
    if invoice.state != InvoiceState.ACCEPTED:
        raise InvalidInputError(detail = ReturnError.INVOICE_NOT_ACCEPTED.value)
    if get_current_time_gmt().date() > return_deadline(invoice.issued_at):
        raise InvalidInputError(detail = ReturnError.RETURN_DEADLINE_PASSED.value)
    return invoice


def return_sale(
    db: Session,
    owner: str,
    request: SaleReturn,
    returned_by: str
) -> CreditNoteOut:
    '''
        Takes back all or part of an invoiced sale at once: the units go back
        to their batches, the money to the buyer, and the Nota de
        Crédito-Débito is numbered and built, PENDING until the SIN receives
        it (`billing_credit_note_submit.py`).

        Args:
            db (Session): The database session.
            owner (str): The shop.
            request (SaleReturn): The sale and what comes back.
            returned_by (str): Who takes it back; the cash leaves their till.

        Returns:
            CreditNoteOut: The note, PENDING.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
            InvalidInputError: The sale cannot be returned (`_check_returnable`),
                a SKU it did not sell or more units than are left, no open
                till of today or not enough cash in it, or a product not
                homologated.
            ServiceUnavailableError: The SIAT is unreachable and there are no
                codes in force; nothing changed.
    '''
    stored = read_sale(db, owner, request.sale_id)
    _check_returnable(db, owner, stored)
    lines = _returned_lines(stored, request)
    amount = round(sum(line.total for line in lines), MONEY_DECIMALS)
    refunds = split_refund(stored, amount)
    cash = cash_of(refunds)
    session_id = require_sale_session(db, owner, returned_by)
    require_cash(db, owner, session_id, cash)

    stamp = stamp_note(db, owner)
    xml = build_note_xml(db, owner, NoteContent(stored, lines, returned_by), stamp)
    lines = _with_movements(lines, give_back(
        db, owner, {line.sku: line.allocations for line in lines},
        StockMove(MovementType.RETURN, returned_by)))
    note = CreditNoteOut(
        credit_note_id = new_id(), sale_id = request.sale_id, number = stamp.number,
        cuf = stamp.cuf, cufd = stamp.codes.cufd, issued_at = stamp.issued_at,
        qr_url = sin_qr_url(stamp.emitter.nit, stamp.cuf, stamp.number),
        state = InvoiceState.PENDING, lines = lines, amount_returned = amount,
        tax_credit = tax_credit(amount), refunds = refunds,
        created_by = returned_by, created_at = now_iso(),
        # The cash refunded counts against this till while the note stands.
        refund_session_id = session_id if cash > 0 else None
    )
    stored.setdefault('credit_notes', []).append({**note.model_dump(mode = 'json'), 'xml': xml})
    store_sale(db, stored)

    message = (f'Credit note {stamp.number} of sale {stored["number"]} registered for '
               f'{owner}, waiting for the SIN: returned {amount}.')
    logger.info(message)
    # The note is known by the id the database gave it.
    return note.model_copy(
        update = {'credit_note_id': stored['credit_notes'][-1]['credit_note_id']})


def _with_movements(
    lines: list[CreditNoteLineOut],
    moved: list[InventoryMovement]
) -> list[CreditNoteLineOut]:
    '''
        Each unit returned keeps the stock movement it came back with: the
        stock card took the allocations in the order the lines carry them.

        Args:
            lines (list[CreditNoteLineOut]): The returned lines.
            moved (list[InventoryMovement]): The movements, in that order.

        Returns:
            list[CreditNoteLineOut]: The lines, each allocation with its movement.
    '''
    movements = iter(moved)
    return [line.model_copy(update = {'allocations': [
        allocation.model_copy(update = {'movement_id': next(movements).id})
        for allocation in line.allocations]}) for line in lines]


def mail_note(
    db: Session,
    owner: str,
    stored: dict[str, Any],
    note: CreditNoteOut
) -> CreditNoteOut:
    '''
        Mails the note, once the SIN accepted it, when the buyer gave an
        address, as the invoice was, and keeps when it went out. A failure
        leaves the note as it was: it is valid anyway, and the note shows it
        was not sent.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            stored (dict[str, Any]): The sale as stored, the note already in it.
            note (CreditNoteOut): The note.

        Returns:
            CreditNoteOut: The note, with when it was mailed.
    '''
    if not buyer_email(stored):
        return note
    item = next(item for item in stored['credit_notes']
                if item['credit_note_id'] == note.credit_note_id)
    if not send_credit_note(CreditNoteMail(sale_out(stored), note), item['xml'],
                            get_settings(db, owner)):
        return note
    item['emailed_at'] = now_iso()
    store_sale(db, stored)
    return note.model_copy(update = {'emailed_at': item['emailed_at']})


def list_credit_notes(
    db: Session,
    owner: str,
    sale_id: str
) -> CreditNotesResponse:
    '''
        The returns of one sale.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            sale_id (str): The sale.

        Returns:
            CreditNotesResponse: Its notes, oldest first.

        Raises:
            RegisterNotFoundError: No such sale in this shop.
    '''
    stored = read_sale(db, owner, sale_id)
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    items = [note_out(note) for note in stored.get('credit_notes') or []]
    return CreditNotesResponse(items = items, total = len(items))


def cancel_credit_note(
    db: Session,
    owner: str,
    cancellation: CreditNoteCancellation,
    cancelled_by: str
) -> CreditNoteOut:
    '''
        Cancels a note at the SIN and undoes the return: the units leave their
        batches again and the refund stops counting in its till.

        The units are taken before the SIN is asked, as a sale takes them, and
        given back if it refuses: a shelf that sold them since cannot be left
        owing units to a note the SIN no longer holds.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            cancellation (CreditNoteCancellation): The sale, the note and why.
            cancelled_by (str): Who cancels it.

        Returns:
            CreditNoteOut: The note, cancelled.

        Raises:
            RegisterNotFoundError: No such sale or note in this shop.
            InvalidInputError: Already cancelled, not at the SIN yet (PENDING
                or REJECTED), once reverted, past the
                ninth of the next month, the refund's till is closed, the units
                are no longer on the shelf, or the SIN refused.
            ServiceUnavailableError: The SIAT is unreachable; nothing changed.
    '''
    stored = read_sale(db, owner, cancellation.sale_id)
    position, note = find_note(stored, cancellation.credit_note_id)
    if note.state is InvoiceState.CANCELLED:
        raise InvalidInputError(detail = ReturnError.CREDIT_NOTE_CANCELLED.value)
    # On its way to the SIN or refused: there is nothing to cancel there.
    if note.state is not InvoiceState.ACCEPTED:
        raise InvalidInputError(detail = BillingError.INVOICE_NOT_YET_AT_SIN.value)
    if note.reverted_at:
        raise InvalidInputError(detail = ReversalError.CANCELLATION_REVERTED.value)
    if get_current_time_gmt().date() > cancellation_deadline(note.issued_at):
        raise InvalidInputError(detail = BillingError.CANCELLATION_DEADLINE_PASSED.value)
    if note.refund_session_id:
        require_till_open(db, owner, note.refund_session_id)

    units = {line.sku: line.allocations for line in note.lines}
    draw_down(db, owner, units, StockMove(MovementType.RETURN_REVERSAL, cancelled_by))
    try:
        receipt = siat_client.cancel_credit_note(
            emitter_for(db, owner),
            _cancellation_request(db, owner, note.cuf, cancellation.reason_code))
    except ServiceUnavailableError:
        give_back(db, owner, units, StockMove(MovementType.RETURN, cancelled_by))
        raise
    if not receipt.accepted:
        give_back(db, owner, units, StockMove(MovementType.RETURN, cancelled_by))
        error_msg = (f'SIAT refused to cancel credit note {note.number} of sale '
                     f'{stored["number"]} for {owner}: {receipt.messages or "no messages"}')
        logger.error(error_msg)
        raise InvalidInputError(detail = BillingError.SIAT_REFUSED.value)

    cancelled = note.model_copy(update = {
        'state': InvoiceState.CANCELLED, 'cancellation_reason': cancellation.reason_code,
        'siat_state': receipt.state, 'cancelled_at': now_iso(), 'cancelled_by': cancelled_by
    })
    stored['credit_notes'][position].update(cancelled.model_dump(mode = 'json'))
    store_sale(db, stored)
    if buyer_email(stored):
        reasons = {entry.code: entry.description for entry in get_catalog(
            db, owner, SiatCatalog.CANCELLATION_REASONS).entries}
        send_credit_note_cancellation(
            CreditNoteMail(sale_out(stored), cancelled),
            reasons.get(str(cancellation.reason_code), str(cancellation.reason_code)),
            get_settings(db, owner))

    message = f'Credit note {note.number} of sale {stored["number"]} cancelled for {owner}.'
    logger.info(message)
    return cancelled


def note_out(item: dict[str, Any]) -> CreditNoteOut:
    '''
        A stored note as it is answered: its XML stays in the table, as the
        invoice's does.

        Args:
            item (dict[str, Any]): The note as stored in its sale.

        Returns:
            CreditNoteOut: The note, without its XML.
    '''
    return CreditNoteOut(**{key: value for key, value in item.items() if key != 'xml'})


def find_note(
    stored: dict[str, Any] | None,
    credit_note_id: str
) -> tuple[int, CreditNoteOut]:
    '''
        One note of a sale, and where it sits in `credit_notes`.

        Args:
            stored (dict[str, Any] | None): The sale as stored.
            credit_note_id (str): The note.

        Returns:
            tuple[int, CreditNoteOut]: Its position and the note, without its XML.

        Raises:
            RegisterNotFoundError: No such sale or note in this shop.
    '''
    if stored is None:
        raise RegisterNotFoundError(detail = BillingError.SALE_NOT_FOUND.value)
    for index, item in enumerate(stored.get('credit_notes') or []):
        if item['credit_note_id'] == credit_note_id:
            return index, note_out(item)
    raise RegisterNotFoundError(detail = ReturnError.CREDIT_NOTE_NOT_FOUND.value)


def _cancellation_request(
    db: Session,
    owner: str,
    cuf: str,
    reason_code: int
) -> InvoiceCancellation:
    '''
        The SIN's cancellation of one document, with the codes in force today.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            cuf (str): The note's CUF.
            reason_code (int): Code of CANCELLATION_REASONS.

        Returns:
            InvoiceCancellation: The request.
    '''
    codes = current_codes(db, owner)
    return InvoiceCancellation(cuis = codes.cuis, cufd = codes.cufd, cuf = cuf,
                               reason_code = reason_code)


def credit_note_qr(
    db: Session,
    owner: str,
    ref: CreditNoteRef
) -> InvoiceQrOut:
    '''
        The QR a note prints, drawn from the link it stored.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            ref (CreditNoteRef): The sale and the note.

        Returns:
            InvoiceQrOut: The QR as inline SVG.

        Raises:
            RegisterNotFoundError: No such sale or note in this shop.
    '''
    _, note = find_note(read_sale(db, owner, ref.sale_id), ref.credit_note_id)
    return InvoiceQrOut(sale_id = ref.sale_id, svg = qr_svg(note.qr_url))
