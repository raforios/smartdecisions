'''
    A Nota de Crédito-Débito handed to the SIN, apart from its return.

    The return is registered at once and its note waits PENDING
    (`billing_returns.py`); the sending runs in another invocation, from the
    same queue and in the same line of the shop as its invoices
    (`billing_invoice_submit.py`), and the same request can be made by hand.
    The sale's row is locked while it is sent, and a note no longer PENDING is
    left as it is, so it is never sent twice.

    How it ends: accepted, it is mailed to the buyer; refused, it stays
    REJECTED —the return stands— with the SIN's reasons kept verbatim, and is
    issued again under the same number; with the SIN out of reach it stays
    PENDING to be sent by hand, rather than hold up the shop's line of
    invoices behind it.
'''
import gzip
from typing import Any
from urllib.parse import quote

from fastapi import Request
from sqlalchemy.orm import Session

from core.exceptions import ServiceUnavailableError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from schemas.billing_returns import CreditNoteOut, CreditNoteRef
from schemas.billing_siat import InvoiceState
from services import billing_siat_client as siat_client
from services.billing_credit_note_issue import NoteContent, build_note_xml, stamp_note
from services.billing_invoice_submit import lock_sale, queue_sending
from services.billing_returns import find_note, mail_note
from services.billing_sale_records import store_sale
from services.billing_siat import siat_stamp, sin_qr_url
from services.billing_siat_client import InvoiceSubmission
from services.billing_siat_codes import current_codes, emitter_for, renew_refused_cufd


def note_submit_path(ref: CreditNoteRef) -> str:
    '''
        The route that hands a note to the SIN.

        Args:
            ref (CreditNoteRef): The sale and the note.
    '''
    return (f'/v1/billing/sales/{quote(ref.sale_id, safe = "")}/returns/'
            f'{quote(ref.credit_note_id, safe = "")}/submit')


def queue_note_submission(
    db: Session,
    owner: str,
    note: CreditNoteOut,
    request: Request | None
) -> None:
    '''
        Leaves the sending of a PENDING note in the queue, once its return is
        committed.

        Args:
            db (Session): The session of the return.
            owner (str): The shop.
            note (CreditNoteOut): The note just registered or issued again.
            request (Request | None): The incoming request, for the token.
    '''
    if note.state is InvoiceState.PENDING:
        queue_sending(db, owner, note_submit_path(
            CreditNoteRef(sale_id = note.sale_id, credit_note_id = note.credit_note_id)),
            request)


def submit_credit_note(
    db: Session,
    owner: str,
    ref: CreditNoteRef
) -> CreditNoteOut:
    '''
        Hands a PENDING note to the SIN, and mails it to the buyer once it is
        accepted. A note no longer PENDING is left as it is.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            ref (CreditNoteRef): The sale and the note.

        Returns:
            CreditNoteOut: The note — accepted, refused (to be issued again),
                still PENDING when the SIN cannot be reached, or as it was.

        Raises:
            RegisterNotFoundError: No such sale or note in this shop.
    '''
    stored = lock_sale(db, owner, ref.sale_id)
    position, note = find_note(stored, ref.credit_note_id)
    if note.state is not InvoiceState.PENDING:
        return note
    item: dict[str, Any] = stored['credit_notes'][position]
    try:
        receipt = siat_client.send_credit_note(emitter_for(db, owner), InvoiceSubmission(
            cuis = current_codes(db, owner).cuis, cufd = note.cufd,
            archive = gzip.compress(item['xml'].encode('utf-8')),
            # When it is sent, not when it was issued: the SIN takes the sending
            # within five minutes of its clock.
            sent_at = siat_stamp(get_current_time_gmt())
        ))
    except ServiceUnavailableError:
        error_msg = (f'Credit note {note.number} of sale {stored["number"]} of {owner} '
                     f'stays PENDING: the SIN cannot be reached.')
        logger.warning(error_msg)
        return note

    if not receipt.accepted:
        error_msg = (f'SIAT refused credit note {note.number} of sale {stored["number"]} '
                     f'for {owner}: {receipt.messages or "no messages"}')
        logger.error(error_msg)
        item.update(state = InvoiceState.REJECTED.value, siat_state = receipt.state,
                    rejections = list(receipt.messages))
        store_sale(db, stored)
        return note.model_copy(update = {'state': InvoiceState.REJECTED,
                                         'siat_state': receipt.state,
                                         'rejections': list(receipt.messages)})

    item.update(state = InvoiceState.ACCEPTED.value, siat_state = receipt.state,
                reception_code = receipt.reception_code)
    store_sale(db, stored)
    message = f'Credit note {note.number} of sale {stored["number"]} accepted for {owner}.'
    logger.info(message)
    return mail_note(db, owner, stored, note.model_copy(update = {
        'state': InvoiceState.ACCEPTED, 'siat_state': receipt.state,
        'reception_code': receipt.reception_code}))


def reissue_credit_note(
    db: Session,
    owner: str,
    ref: CreditNoteRef
) -> CreditNoteOut:
    '''
        Builds again a note the SIN refused, under the same number with a new
        moment and CUF —and a new CUFD when the SIN refused the one it
        carried—, PENDING to be sent. The return it records stands as it
        was; a note that is not REJECTED is left as it is.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            ref (CreditNoteRef): The sale and the note.

        Returns:
            CreditNoteOut: The note, PENDING again, or as it was.

        Raises:
            RegisterNotFoundError: No such sale or note in this shop.
            ServiceUnavailableError: The SIAT is unreachable and there are no
                codes in force.
    '''
    stored = lock_sale(db, owner, ref.sale_id)
    position, note = find_note(stored, ref.credit_note_id)
    if note.state is not InvoiceState.REJECTED:
        return note
    renew_refused_cufd(db, owner, note.rejections)
    stamp = stamp_note(db, owner, note.number)
    xml = build_note_xml(db, owner, NoteContent(stored, note.lines, note.created_by), stamp)
    again = note.model_copy(update = {
        'state': InvoiceState.PENDING, 'cuf': stamp.cuf, 'cufd': stamp.codes.cufd,
        'issued_at': stamp.issued_at, 'siat_state': None, 'rejections': [],
        'qr_url': sin_qr_url(stamp.emitter.nit, stamp.cuf, stamp.number)})
    stored['credit_notes'][position].update(**again.model_dump(mode = 'json'), xml = xml)
    store_sale(db, stored)
    message = f'Credit note {note.number} of sale {stored["number"]} built again for {owner}.'
    logger.info(message)
    return again
