'''
    Issuing again the invoice the SIN refused.

    What they protect: a refused invoice is issued again from the stored sale,
    with the buyer corrected, under the same number and mailed once accepted;
    only a standing sale with a refused invoice can be issued again.
'''
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from core import utils
from core.exceptions import InvalidInputError
from controllers import billing as controllers
from schemas.billing import BillingError, Buyer, InvoiceAgainIn, SaleNoteOut
from schemas.billing_siat import InvoiceState
from services import billing_invoice_again, billing_invoice_submit, billing_invoicing, billing_sales
from services import billing_siat_client as siat_client
from services.billing_siat_client import SiatReceipt
from tests.test_billing import CASHIER, OWNER, _database, sent_to_sin # pylint: disable=unused-import
from tests.test_billing_sale_invoice import CODES, _invoicing_shop, _sell

CORRECTED = Buyer(name = 'Ana Quispe', document = '7654321', document_type = 1,
                  email = 'ana@correo.bo')


@pytest.fixture(name = 'sin')
def _sin(monkeypatch: pytest.MonkeyPatch) -> dict:
    '''
        The SIN, standing in: it refuses until told otherwise; mails are counted.

        Returns:
            dict: `accept` to switch it, and the mails sent in `mailed`.
    '''
    state = {'accept': False, 'mailed': []}

    def _send(
        emitter, # pylint: disable=unused-argument
        submission # pylint: disable=unused-argument
    ):
        if state['accept']:
            return SiatReceipt(accepted = True, reception_code = 'REC1', state = '908')
        return SiatReceipt(accepted = False, state = '902', messages = ['1037: NIT invalido'])

    monkeypatch.setattr(billing_invoicing, 'current_codes', lambda *_: CODES)
    monkeypatch.setattr(siat_client, 'send_invoice', _send)
    monkeypatch.setattr(billing_invoice_submit, 'mail_invoice',
                        lambda *args: state['mailed'].append(args))
    return state


def test_a_refused_invoice_is_issued_again_with_its_buyer_corrected(
    db,
    sin
):
    '''Same number, the corrected buyer on the invoice, mailed once accepted.'''
    _invoicing_shop(db)
    refused = _sell(db)
    sin['accept'] = True
    again = sent_to_sin(db, billing_invoice_again.invoice_again(
        db, OWNER, refused.sale_id, InvoiceAgainIn(buyer = CORRECTED)))
    assert (again.invoice.state, again.invoice.number) == \
        (InvoiceState.ACCEPTED, refused.invoice.number)
    assert (again.buyer.document, again.invoice.rejections) == ('7654321', [])
    assert len(sin['mailed']) == 1


def test_only_a_refused_invoice_is_issued_again(
    db,
    sin
):
    '''An accepted invoice is not issued twice.'''
    _invoicing_shop(db)
    sin['accept'] = True
    sale = _sell(db)
    with pytest.raises(InvalidInputError) as refused:
        billing_invoice_again.invoice_again(db, OWNER, sale.sale_id, InvoiceAgainIn())
    assert refused.value.detail == BillingError.INVOICE_NOT_REJECTED.value


def test_issuing_again_is_audited_and_returns_the_sale(
    db,
    sin
):
    '''The endpoint returns its model and is audited.'''
    _invoicing_shop(db)
    refused = _sell(db)
    sin['accept'] = True
    audited = []

    def _record(
        result, # pylint: disable=unused-argument
        kwargs, # pylint: disable=unused-argument
        spec
    ):
        audited.append((spec.entity_name, spec.action))
        return {}

    with patch.object(utils, '_audit_payload', _record), \
            patch.object(utils, 'send_audit_event', AsyncMock()):
        sale = asyncio.run(controllers.invoice_again_controller(
            db = db, owner = OWNER, target = (refused.sale_id, InvoiceAgainIn()),
            request = None, current_user = CASHIER))
    assert isinstance(sale, SaleNoteOut)
    assert audited == [('SaleNote', 'INVOICE_AGAIN')]
    assert billing_sales.list_sales(db, OWNER).total == 1
