'''
    A Nota de Crédito-Débito handed to the SIN apart from its return.

    What they protect: a return is registered at once with its note PENDING
    and nothing sent; sending it once accepts and mails it, again does
    nothing; a SIN out of reach leaves it PENDING; a refusal leaves it
    REJECTED with the return standing, and issued again it keeps its number
    with a new CUF; a note not at the SIN is not cancelled; only a PENDING
    note with a token is queued.
'''
from datetime import datetime, timezone

import pytest

from core.exceptions import InvalidInputError, ServiceUnavailableError
from schemas.billing import BillingError, SiatReceipt
from schemas.billing_returns import CreditNoteRef, ReturnLineIn, SaleReturn, SaleReturnIn
from schemas.billing_siat import InvoiceState
from services import billing_credit_note_submit, billing_returns
from services import billing_siat_client as siat_client
from tests.test_billing import CASHIER, OWNER, _database # pylint: disable=unused-import
from tests.test_billing_invoice_submit import _Request
from tests.test_billing_mail import _ses # pylint: disable=unused-import
from tests.test_billing_returns import ( # pylint: disable=unused-import
    _adjustments,
    _cancel,
    _mailed_sale,
    _refunds_in_till,
    _sale,
    sent_note
)
from tests.test_billing_sale_invoice import _sent, _stock # pylint: disable=unused-import


def _pending(
    db,
    sale_id: str
):
    '''One unit of the sale back, its note not sent yet.'''
    return billing_returns.return_sale(db, OWNER, SaleReturn(
        sale_id = sale_id, body = SaleReturnIn(lines = [ReturnLineIn(sku = 'CONS1',
                                                                     quantity = 1)])), CASHIER)


def _ref(note) -> CreditNoteRef:
    '''Which note of which sale.'''
    return CreditNoteRef(sale_id = note.sale_id, credit_note_id = note.credit_note_id)


def test_a_return_stands_at_once_and_its_note_is_sent_once(
    db,
    sent, # pylint: disable=unused-argument
    adjustments,
    ses
):
    '''Registered: units and cash back, nothing sent; sent: accepted, mailed; again: nothing.'''
    sale = _mailed_sale(db)
    ses.mails.clear()
    note = _pending(db, sale.sale_id)
    assert (note.state, adjustments, _stock(db), _refunds_in_till(db)) == (
        InvoiceState.PENDING, [], 9, 100.0)

    accepted = sent_note(db, note)
    assert (accepted.state, accepted.reception_code, len(ses.mails)) == (
        InvoiceState.ACCEPTED, 'NCD1', 1)
    again = sent_note(db, note)
    assert (again.state, len(adjustments), len(ses.mails)) == (InvoiceState.ACCEPTED, 1, 1)


def test_a_sin_out_of_reach_leaves_the_note_pending(
    db,
    sale,
    adjustments, # pylint: disable=unused-argument
    monkeypatch
):
    '''No answer: still PENDING, to be sent by hand, without failing the queue.'''
    def _away(*_):
        raise ServiceUnavailableError(detail = BillingError.SIAT_UNREACHABLE.value)

    monkeypatch.setattr(siat_client, 'send_credit_note', _away)
    note = sent_note(db, _pending(db, sale.sale_id))
    assert note.state is InvoiceState.PENDING


def test_a_refused_note_keeps_the_return_and_is_issued_again(
    db,
    sale,
    adjustments,
    monkeypatch
):
    '''
        Refused: REJECTED with the SIN's reasons kept, the return standing, not
        cancellable; again: same number, new CUF, no reasons shown.
    '''
    accepting = siat_client.send_credit_note
    monkeypatch.setattr(siat_client, 'send_credit_note', lambda *_: SiatReceipt(
        accepted = False, state = '902', messages = ['1037: NOTA RECHAZADA']))
    refused = sent_note(db, _pending(db, sale.sale_id))
    assert (refused.state, _stock(db), _refunds_in_till(db)) == (
        InvoiceState.REJECTED, 9, 100.0)
    stored = billing_credit_note_submit.submit_credit_note(db, OWNER, _ref(refused))
    assert refused.rejections == stored.rejections == ['1037: NOTA RECHAZADA']
    with pytest.raises(InvalidInputError) as cancelled:
        _cancel(db, refused)
    assert cancelled.value.detail == BillingError.INVOICE_NOT_YET_AT_SIN.value

    monkeypatch.setattr(siat_client, 'send_credit_note', accepting)
    again = billing_credit_note_submit.reissue_credit_note(db, OWNER, _ref(refused))
    assert (again.state, again.number) == (InvoiceState.PENDING, refused.number)
    assert again.cuf != refused.cuf
    assert again.rejections == []
    accepted = sent_note(db, again)
    assert (accepted.state, accepted.number, len(adjustments)) == (
        InvoiceState.ACCEPTED, refused.number, 1)
    assert billing_credit_note_submit.reissue_credit_note(db, OWNER, _ref(accepted)) == accepted
    assert _stock(db) == 9


def test_only_a_pending_note_with_a_token_is_queued(
    db,
    sale,
    adjustments, # pylint: disable=unused-argument
    monkeypatch
):
    '''Queued in the shop's line with the token; without one, or once sent, nothing.'''
    queued = []
    monkeypatch.setattr('services.billing_invoice_submit.after_commit',
                        lambda _, action: action())
    monkeypatch.setattr('services.billing_invoice_submit.queue_request',
                        lambda url, owner, request: queued.append((url, owner, request)))
    note = _pending(db, sale.sale_id)
    billing_credit_note_submit.queue_note_submission(db, OWNER, note, _Request({}))
    assert not queued
    billing_credit_note_submit.queue_note_submission(
        db, OWNER, note, _Request({'Authorization': 'Bearer T'}))
    billing_credit_note_submit.queue_note_submission(
        db, OWNER, sent_note(db, note), _Request({'Authorization': 'Bearer T'}))

    path = f'/v1/billing/sales/{note.sale_id}/returns/{note.credit_note_id}/submit'
    assert [request['path'] for _, _, request in queued] == [path]


def test_a_note_sent_later_carries_the_moment_it_is_sent(
    db,
    sale,
    adjustments, # pylint: disable=unused-argument
    monkeypatch
):
    '''
        Sent hours after it was issued, the note says when it is sent: the
        SIN refuses a sending more than five minutes off its clock (935).
    '''
    seen = []

    def _accept(
        _emitter,
        submission
    ):
        seen.append(submission.sent_at)
        return SiatReceipt(accepted = True, state = '908', reception_code = 'NCD9', messages = [])

    note = _pending(db, sale.sale_id)
    monkeypatch.setattr('services.billing_credit_note_submit.get_current_time_gmt',
                        lambda: datetime(2030, 1, 2, 10, 0, tzinfo = timezone.utc))
    monkeypatch.setattr(siat_client, 'send_credit_note', _accept)
    sent_note(db, note)
    assert seen == ['2030-01-02T10:00:00.000']
    assert note.issued_at != seen[0]
