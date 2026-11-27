'''
    A receipt VENDER resends with other quantities.

    What it protects: the same again is a duplicate; other quantities never
    change the receipt by themselves: they wait as a replacement, and VENDER
    reads it pending in the receipt's status; confirmed, what grew is placed
    and what shrank taken back from the last locations; refused, the receipt
    stays and the resend is an inconsistency; a newer resend replaces the
    one pending; a replacement is decided once, by someone of its facility,
    and never takes back what already went out.
'''
import pytest
from sqlalchemy import select

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from models.wms_integration import Discrepancy, ReceiptReplacement
from schemas.wms_inbound import InboundError, InboundStatus
from schemas.wms_outbound import OutboundIn
from schemas.wms_replacements import ReplacementError, ReplacementQuery, ReplacementStatus
from services import wms_inbound, wms_inbound_records, wms_outbound, wms_placement
from services import wms_replacement_decisions as decisions
from services.wms_members import CALLER, Caller
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt
from tests.test_wms_placement import _held, _warehouse


def _receipt(
    db,
    quantity: float
):
    return wms_placement.receive_receipt(db, CLIENT, receipt('NI-000123', quantity), VENDER)


def _pending(db) -> list[int]:
    return [one.replacement_id for one in decisions.list_replacements(
        db, CLIENT, ReplacementQuery()).items]


def test_other_quantities_wait_until_the_warehouse_confirms_them(db):
    '''100 instead of 60: CONFIRMATION_REQUIRED, 60 stay; applied, 100; 30 applied: 70 back.'''
    warehouse_id, _ = _warehouse(db)
    first = _receipt(db, 60)
    again = _receipt(db, 60)
    assert (again.status, again.reason) == (InboundStatus.REJECTED, InboundError.DUPLICATE_REQUEST)

    grown = _receipt(db, 100)
    assert (grown.request_id, grown.status, grown.reason, grown.replaced) == (
        first.request_id, InboundStatus.COMPLETED, InboundError.CONFIRMATION_REQUIRED, False)
    assert [(one.sku, one.lot, one.quantity_recorded, one.quantity_sent)
            for one in grown.differences] == [('NUT-GALL-40', 'L-2611-07', 60, 100)]
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 60
    status = wms_inbound.inbound_status(db, CLIENT, int(first.request_id))
    assert (status.replacement.status, len(status.replacement.differences)) == (
        ReplacementStatus.PENDING, 1)

    applied = decisions.apply_replacement(db, CLIENT, _pending(db)[0], MANAGER)
    assert (applied.status, applied.decided_by) == (ReplacementStatus.APPLIED, MANAGER)
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 100
    assert wms_inbound.inbound_status(db, CLIENT, int(first.request_id)).replacement.status is \
        ReplacementStatus.APPLIED

    _receipt(db, 30)
    decisions.apply_replacement(db, CLIENT, _pending(db)[0], MANAGER)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 30)]}
    line = wms_inbound_records.list_inbound(db, CLIENT, None).items[0].lines[0]
    assert (line.quantity, line.quantity_done) == (30, 30)


def test_a_refused_replacement_is_an_inconsistency_and_a_newer_one_replaces_it(db):
    '''80 then 90 pending: only 90 waits; refused, 60 stay and REPLACEMENT_REFUSED is kept.'''
    warehouse_id, _ = _warehouse(db)
    _receipt(db, 60)
    _receipt(db, 80)
    _receipt(db, 90)
    pending = decisions.list_replacements(db, CLIENT, ReplacementQuery()).items
    assert [[(one.quantity_recorded, one.quantity_sent) for one in item.differences]
            for item in pending] == [[(60, 90)]]

    refused = decisions.refuse_replacement(db, CLIENT, pending[0].replacement_id, MANAGER)
    assert refused.status is ReplacementStatus.REFUSED and _pending(db) == []
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 60
    kept = db.scalars(select(Discrepancy)).one()
    assert (kept.reason, [(float(one.quantity_recorded), float(one.quantity_sent))
                          for one in kept.lines]) == (InboundError.REPLACEMENT_REFUSED, [(60, 90)])
    with pytest.raises(RegisterAlreadyExistsError) as twice:
        decisions.apply_replacement(db, CLIENT, pending[0].replacement_id, MANAGER)
    assert twice.value.detail == ReplacementError.ALREADY_DECIDED.value
    assert len(db.scalars(select(ReceiptReplacement)).all()) == 1


def test_a_replacement_never_takes_back_what_went_out_nor_is_decided_from_afar(db):
    '''60 placed, 50 out, 5 asked: STOCK_ALREADY_TAKEN at once; 20 asked then 45 out: refused.'''
    warehouse_id, _ = _warehouse(db)
    _receipt(db, 60)
    _receipt(db, 20)
    replacement_id = _pending(db)[0]
    token = CALLER.set(Caller(email = 'almacen@proani.com.bo', sees_all = False,
                              facility_id = 999))
    try:
        with pytest.raises(RegisterNotFoundError) as afar:
            decisions.apply_replacement(db, CLIENT, replacement_id, MANAGER)
        assert decisions.list_replacements(db, CLIENT, ReplacementQuery()).items == []
    finally:
        CALLER.reset(token)
    assert afar.value.detail == ReplacementError.REPLACEMENT_NOT_FOUND.value

    wms_outbound.receive_outbound(db, CLIENT, OutboundIn.model_validate({
        'kind': 'SALIDA', 'Id': 'PD-1', 'document_date': '20261113', 'supplier': 'UNI01',
        'warhouseCode': '1', 'items': [{'sku': 'NUT-GALL-40', 'units': 45}]}), VENDER)
    with pytest.raises(RegisterAlreadyExistsError) as short:
        decisions.apply_replacement(db, CLIENT, replacement_id, MANAGER)
    assert short.value.detail == InboundError.STOCK_ALREADY_TAKEN.value
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 15
    lowered = _receipt(db, 5)
    assert (lowered.status, lowered.reason) == (
        InboundStatus.REJECTED, InboundError.STOCK_ALREADY_TAKEN)
    with pytest.raises(RegisterNotFoundError):
        decisions.refuse_replacement(db, CLIENT, 999999, MANAGER)
