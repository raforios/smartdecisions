'''
    The report of receipts and dispatch orders between two dates.

    What it protects: documents are taken by VENDER's date, each line with
    what VENDER sent and what the warehouse did; the same documents add up
    by product; the inconsistencies come by the day they arrived; the first
    day never goes after the last; someone of a facility sees only its own.
'''
from datetime import date, datetime

import pytest

from core.db_connection import TIMEZONE
from core.exceptions import InvalidInputError
from schemas.wms_direct import DirectKind
from schemas.wms_inbound import InboundError
from schemas.wms_report import ReportError, ReportQuery
from services import wms_outbound, wms_placement, wms_report
from services.wms_members import CALLER, Caller
from tests.layout_fixtures import CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt
from tests.test_wms_outbound import order
from tests.test_wms_placement import _warehouse

TODAY = datetime.now(TIMEZONE).date()


def _report(
    db,
    date_from: date,
    date_to: date
):
    return wms_report.movements_report(db, CLIENT, ReportQuery(date_from = date_from,
                                                               date_to = date_to))


def test_the_report_gives_what_vender_sent_and_what_the_warehouse_did(db):
    '''By document and by product, with the resend not applied as an inconsistency.'''
    _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 4), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 6), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 50), VENDER)

    report = _report(db, date(2026, 11, 12), TODAY)
    assert [(one.kind, one.vender_id, [(line.quantity, line.quantity_done)
                                       for line in one.lines]) for one in report.documents] == [
        (DirectKind.RECEIPT, 'NI-1', [(10, 10)]), (DirectKind.ORDER, 'PD-1', [(4, 4)]),
        (DirectKind.ORDER, 'PD-2', [(50, 6)])]
    assert [(one.sku, one.received, one.placed, one.ordered, one.taken)
            for one in report.products] == [('NUT-GALL-40', 10, 10, 54, 10)]
    assert [(one.vender_id, one.reason, [(diff.quantity_recorded, diff.quantity_sent)
                                         for diff in one.differences])
            for one in report.inconsistencies] == [
        ('PD-1', InboundError.RESENT_WITH_DIFFERENCES, [(4, 6)])]

    orders_day = _report(db, date(2026, 11, 13), date(2026, 11, 13))
    assert [one.vender_id for one in orders_day.documents] == ['PD-1', 'PD-2']
    assert orders_day.inconsistencies == []


def test_the_report_refuses_reversed_dates_and_keeps_to_the_facility(db):
    '''DATES_REVERSED; a clerk of another facility reads nothing.'''
    _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 4), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 6), VENDER)
    with pytest.raises(InvalidInputError) as reversed_days:
        _report(db, date(2026, 11, 13), date(2026, 11, 12))
    assert reversed_days.value.detail == ReportError.DATES_REVERSED.value

    token = CALLER.set(Caller(email = 'almacen@proani.com.bo', sees_all = False,
                              facility_id = 999))
    try:
        report = _report(db, date(2026, 11, 1), TODAY)
    finally:
        CALLER.reset(token)
    assert (report.documents, report.products, report.inconsistencies) == ([], [], [])
