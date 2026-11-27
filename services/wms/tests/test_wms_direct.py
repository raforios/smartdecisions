'''
    The receipts and orders the warehouse registers directly when VENDER
    cannot be reached.

    What they protect: a direct receipt is placed and a direct order taken
    out at once, like VENDER's; both wait pending, without VENDER's id,
    until VENDER confirms each with its own; once confirmed, VENDER sending
    the same document with that id is a duplicate, never a second one; a
    confirmation names a direct document of the client, never another
    document's id nor a second id; nobody registers one in a facility they
    do not see.
'''
import pytest

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms_direct import ConfirmIn, DirectError, DirectKind
from schemas.wms_inbound import DocumentBody, InboundError, InboundStatus
from schemas.wms_outbound import OutboundBody, OutboundStatus
from services import wms_direct, wms_outbound, wms_placement
from services.wms_members import CALLER, Caller
from tests.layout_fixtures import CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt
from tests.test_wms_outbound import order
from tests.test_wms_placement import _held, _warehouse

CLERK = 'almacen@proani.com.bo'


def _body(
    data: DocumentBody,
    kind: type[DocumentBody]
) -> DocumentBody:
    '''A document of VENDER's as the warehouse's form writes it: without its id.'''
    return kind.model_validate(data.model_dump(exclude = {'vender_id', 'kind', 'initial_load'}))


def _confirm(
    db,
    kind: DirectKind,
    document_id: str,
    vender_id: str
):
    return wms_direct.confirm_direct(db, CLIENT, ConfirmIn(
        kind = kind, document_id = int(document_id), vender_id = vender_id), VENDER)


def test_a_direct_receipt_waits_until_vender_confirms_it(db):
    '''Placed at once, pending until confirmed; then VENDER's same receipt is a duplicate.'''
    warehouse_id, _ = _warehouse(db)
    accepted = wms_direct.direct_receipt(db, CLIENT, _body(receipt('NI-9', 10), DocumentBody),
                                         CLERK)
    assert accepted.status is InboundStatus.COMPLETED
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 10)]}

    pending = wms_direct.list_pending(db, CLIENT).items
    assert [(one.kind, one.document_id, one.registered_by) for one in pending] == [
        (DirectKind.RECEIPT, int(accepted.request_id), CLERK)]
    assert (pending[0].lines[0].sku, pending[0].lines[0].lot, pending[0].lines[0].units) == (
        'NUT-GALL-40', 'L-2611-07', 10)

    confirmed = _confirm(db, DirectKind.RECEIPT, accepted.request_id, 'NI-9')
    assert confirmed.vender_id == 'NI-9' and wms_direct.list_pending(db, CLIENT).items == []
    again = wms_placement.receive_receipt(db, CLIENT, receipt('NI-9', 10), VENDER)
    assert (again.request_id, again.reason) == (accepted.request_id,
                                                InboundError.DUPLICATE_REQUEST)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 10)]}


def test_a_direct_order_is_taken_out_and_confirmed(db):
    '''Taken out at once, pending apart from an old order with no id; then a duplicate.'''
    warehouse_id, _ = _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    old = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 1), VENDER)
    wms_outbound.find_order(db, CLIENT, int(old.order_id)).vender_id = None
    accepted = wms_direct.direct_order(db, CLIENT, _body(order('PD-9', 4), OutboundBody), CLERK)
    assert accepted.status is OutboundStatus.COMPLETED
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 5)]}
    assert [(one.kind, one.document_id) for one in wms_direct.list_pending(db, CLIENT).items] == [
        (DirectKind.ORDER, int(accepted.order_id))]

    _confirm(db, DirectKind.ORDER, accepted.order_id, 'PD-9')
    again = wms_outbound.receive_outbound(db, CLIENT, order('PD-9', 4), VENDER)
    assert (again.order_id, again.reason) == (accepted.order_id, InboundError.DUPLICATE_REQUEST)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 5)]}


def test_a_confirmation_names_one_direct_document_and_one_id(db):
    '''VENDER's own receipt, an id taken, a second id: refused; the same id again is fine.'''
    _warehouse(db)
    sent = wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    direct = wms_direct.direct_receipt(db, CLIENT, _body(receipt('NI-2', 5), DocumentBody),
                                       CLERK)

    with pytest.raises(RegisterNotFoundError) as missing:
        _confirm(db, DirectKind.RECEIPT, sent.request_id, 'NI-7')
    with pytest.raises(RegisterNotFoundError):
        _confirm(db, DirectKind.ORDER, direct.request_id, 'NI-7')
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        _confirm(db, DirectKind.RECEIPT, direct.request_id, 'NI-1')
    _confirm(db, DirectKind.RECEIPT, direct.request_id, 'NI-2')
    assert _confirm(db, DirectKind.RECEIPT, direct.request_id, 'NI-2').vender_id == 'NI-2'
    with pytest.raises(RegisterAlreadyExistsError) as twice:
        _confirm(db, DirectKind.RECEIPT, direct.request_id, 'NI-3')

    assert missing.value.detail == DirectError.DOCUMENT_NOT_FOUND.value
    assert ConfirmIn.model_validate({'kind': ' salida ', 'document_id': 1, 'Id': 'PD-1'}).kind \
        is DirectKind.ORDER
    assert taken.value.detail == DirectError.ID_TAKEN.value
    assert twice.value.detail == DirectError.ALREADY_CONFIRMED.value


def test_nobody_registers_a_direct_document_in_a_facility_they_do_not_see(db):
    '''A clerk of another facility gets WAREHOUSE_NOT_FOUND, and nothing is recorded.'''
    _warehouse(db)
    token = CALLER.set(Caller(email = CLERK, sees_all = False, facility_id = 999))
    try:
        with pytest.raises(RegisterNotFoundError) as refused:
            wms_direct.direct_receipt(db, CLIENT, _body(receipt('NI-2', 5), DocumentBody), CLERK)
    finally:
        CALLER.reset(token)
    assert refused.value.detail == InboundError.WAREHOUSE_NOT_FOUND.value
    assert wms_direct.list_pending(db, CLIENT).items == []
