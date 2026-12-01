'''
    The invoice of a sale handed to the SIN apart from the sale.

    What they protect: a sale answers with its invoice numbered and PENDING,
    without waiting for the SIN; sending it once accepts it and mails it,
    sending it again does nothing; a SIN that cannot be reached leaves it
    offline under the same number; a refusal leaves it REJECTED and unmailed;
    a PENDING invoice is neither cancelled nor mailed; only a PENDING invoice
    with the cashier's token leaves its sending in the queue.
'''
import pytest

from core.exceptions import InvalidInputError, ServiceUnavailableError
from schemas.billing import BillingError, SaleLineIn, SaleNoteIn
from schemas.billing_siat import ContingencyStatus, InvoiceState
from services import billing_invoice_submit, billing_invoicing, billing_sales
from services import billing_siat_client as siat_client
from services.billing_siat_client import SiatReceipt
from tests.test_billing import CASHIER, OWNER, _database # pylint: disable=unused-import
from tests.test_billing_sale_invoice import ( # pylint: disable=unused-import
    BUYER,
    CODES,
    _invoicing_shop,
    _sent
)

MAILED_BUYER = BUYER.model_copy(update = {'email': 'ana@correo.bo'})


@pytest.fixture(name = 'mailed')
def _mailed(monkeypatch: pytest.MonkeyPatch) -> list:
    '''
        The mail to the buyer, standing in: it records each invoice mailed.
    '''
    sent = []
    monkeypatch.setattr(billing_sales, 'send_invoice',
                        lambda sale, *_: sent.append(sale.number) or True)
    return sent


def _pending(
    db,
    buyer = MAILED_BUYER
):
    '''A sale of two units of the consulting product, its invoice not sent yet.'''
    return billing_sales.issue_sale(db, OWNER, SaleNoteIn(
        lines = [SaleLineIn(sku = 'CONS1', quantity = 2)], buyer = buyer), CASHIER)


def test_a_sale_answers_pending_and_its_invoice_is_sent_once(
    db,
    sent,
    mailed
):
    '''Numbered at the sale, nothing at the SIN; sent: accepted and mailed; again: nothing.'''
    _invoicing_shop(db)
    sale = _pending(db)
    assert (sale.invoice.state, sale.invoice.number, sent, mailed) == (
        InvoiceState.PENDING, 1, [], [])

    accepted = billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)
    assert (accepted.invoice.state, accepted.invoice.reception_code) == (
        InvoiceState.ACCEPTED, 'REC1')
    assert accepted.invoice.cuf == sale.invoice.cuf and sent[0].cufd == CODES.cufd
    again = billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)
    assert (again.invoice.state, len(sent), mailed) == (InvoiceState.ACCEPTED, 1, [sale.number])


def test_a_sin_out_of_reach_leaves_it_offline_under_the_same_number(
    db,
    monkeypatch
):
    '''The SIN does not answer the sending: offline, same number, its own CUF.'''
    _invoicing_shop(db)
    monkeypatch.setattr(billing_invoicing, 'current_codes', lambda *_: CODES)
    sale = _pending(db, BUYER)

    def _away(*_):
        raise ServiceUnavailableError(detail = BillingError.SIAT_UNREACHABLE.value)

    monkeypatch.setattr(siat_client, 'send_invoice', _away)
    offline = billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)
    assert (offline.invoice.state, offline.invoice.number) == (InvoiceState.OFFLINE, 1)
    assert offline.invoice.cuf != sale.invoice.cuf


def test_a_refused_invoice_stays_rejected_and_unmailed(
    db,
    monkeypatch,
    mailed
):
    '''The SIN refuses it: REJECTED with its messages, the sale standing, no mail.'''
    _invoicing_shop(db)
    monkeypatch.setattr(billing_invoicing, 'current_codes', lambda *_: CODES)
    monkeypatch.setattr(siat_client, 'send_invoice', lambda *_: SiatReceipt(
        accepted = False, state = '902', messages = ['1037: NIT invalido']))
    sale = _pending(db)
    refused = billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)
    assert (refused.invoice.state, refused.invoice.rejections, mailed) == (
        InvoiceState.REJECTED, ['1037: NIT invalido'], [])


def test_a_pending_invoice_is_neither_cancelled_nor_mailed(
    db,
    sent # pylint: disable=unused-argument
):
    '''On its way to the SIN, there is nothing to cancel there nor a valid invoice to mail.'''
    _invoicing_shop(db)
    sale = _pending(db)
    with pytest.raises(InvalidInputError) as cancelled:
        billing_sales.cancel_sale(db, OWNER, sale.sale_id, CASHIER, reason_code = 1)
    with pytest.raises(InvalidInputError) as mailed:
        billing_sales.resend_invoice(db, OWNER, sale.sale_id)
    not_yet = BillingError.INVOICE_NOT_YET_AT_SIN.value
    assert cancelled.value.detail == mailed.value.detail == not_yet


class _Request:  # pylint: disable=too-few-public-methods
    '''An incoming request, only its headers.'''
    def __init__(
        self,
        headers: dict[str, str]
    ) -> None:
        self.headers = headers


def test_only_a_pending_invoice_with_a_token_is_queued(
    db,
    monkeypatch,
    sent # pylint: disable=unused-argument
):
    '''Queued in the shop's line with the cashier's token; offline or without a token, nothing.'''
    _invoicing_shop(db)
    queued = []
    monkeypatch.setattr(billing_invoice_submit, 'after_commit', lambda _, action: action())
    monkeypatch.setattr(billing_invoice_submit, 'queue_request',
                        lambda url, owner, request: queued.append((url, owner, request)))
    sale = _pending(db)
    billing_invoice_submit.queue_invoice_submission(db, OWNER, sale, _Request({}))
    assert not queued
    billing_invoice_submit.queue_invoice_submission(
        db, OWNER, sale, _Request({'Authorization': 'Bearer T'}))
    accepted = billing_invoice_submit.submit_sale_invoice(db, OWNER, sale.sale_id)
    billing_invoice_submit.queue_invoice_submission(
        db, OWNER, accepted, _Request({'Authorization': 'Bearer T'}))

    assert queued == [(billing_invoice_submit.INVOICE_QUEUE_URL, OWNER, {
        'method': 'POST', 'path': f'/v1/billing/sales/{sale.sale_id}/invoice/submit', 'body': {},
        'authorization': 'Bearer T'})]


def test_a_recovery_asked_by_hand_is_queued_only_while_offline(
    db,
    monkeypatch
):
    '''Offline: queued with the token; online: recovered, nothing queued.'''
    queued = []
    monkeypatch.setattr(billing_invoice_submit, 'after_commit', lambda _, action: action())
    monkeypatch.setattr(billing_invoice_submit, 'queue_request',
                        lambda url, owner, request: queued.append(request['path']))
    monkeypatch.setattr(billing_invoice_submit, 'contingency_status',
                        lambda *_: ContingencyStatus(offline = True))
    waiting = billing_invoice_submit.queue_recovery(
        db, OWNER, _Request({'Authorization': 'Bearer T'}))
    monkeypatch.setattr(billing_invoice_submit, 'contingency_status',
                        lambda *_: ContingencyStatus(offline = False))
    online = billing_invoice_submit.queue_recovery(
        db, OWNER, _Request({'Authorization': 'Bearer T'}))

    assert (waiting.recovered, waiting.queued, online.recovered) == (False, True, True)
    assert queued == [billing_invoice_submit.RECOVER_PATH]
