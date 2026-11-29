'''
    The warehouse's indicators between two dates.

    What they protect: each receipt is a truck that unloads and each order a
    truck that loads, with their units, how much of the orders went out and
    how long they took; how full each warehouse and aisle is; the lots held
    that expired or expire within the warning days (the client's own when it
    has one); the inconsistencies by reason; the movements per operator; the
    first day never goes after the last; someone of a facility sees only its
    own.
'''
from datetime import date, timedelta

import pytest

from core.exceptions import InvalidInputError
from models.wms import ClientParameter
from schemas.wms_inbound import InboundError
from schemas.wms_report import ReportError, ReportQuery
from services import wms_indicators, wms_outbound, wms_placement
from services.wms_members import CALLER, Caller
from tests.layout_fixtures import CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt
from tests.test_wms_outbound import order
from tests.test_wms_placement import _warehouse
from tests.test_wms_report import TODAY


def _stamp(day: date) -> str:
    return day.strftime('%Y%m%d')


def _indicators(
    db,
    date_from: date = date(2026, 11, 12)
):
    return wms_indicators.indicators(db, CLIENT, ReportQuery(date_from = date_from,
                                                             date_to = TODAY))


def _documents(db) -> None:
    '''Sacks, salt about to expire and salt expired; two orders of sacks, one resent.'''
    _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    wms_placement.receive_receipt(db, CLIENT, receipt(
        'NI-2', 5, sku = 'SAL-MIN-25', lot = 'L-SOON',
        expiry_date = _stamp(TODAY + timedelta(days = 10))), VENDER)
    wms_placement.receive_receipt(db, CLIENT, receipt(
        'NI-3', 3, sku = 'SAL-MIN-25', lot = 'L-OLD',
        expiry_date = _stamp(TODAY - timedelta(days = 5))), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 4), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 6), VENDER)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 50), VENDER)


def test_the_indicators_of_the_trucks_the_stock_and_the_operators(db):
    '''Three trucks unload 18 units; two load, 10 of 54 out; salt expired and about to.'''
    _documents(db)
    found = _indicators(db)

    receipts, orders = found.receipts, found.orders
    assert (receipts.documents, receipts.units, receipts.placed, receipts.completed,
            receipts.waiting) == (3, 18, 18, 3, 0)
    assert [(one.day, one.documents, one.units, one.done) for one in receipts.by_day] == [
        (date(2026, 11, 12), 3, 18, 18)]
    assert [(one.day, one.units, one.done) for one in orders.by_day] == [
        (date(2026, 11, 13), 54, 10)]
    assert (orders.documents, orders.units, orders.taken, orders.fill_rate_pct,
            orders.completed) == (2, 54, 10, 18.5, 1)
    assert receipts.average_hours is not None and orders.average_hours is not None
    assert [(one.lot, one.quantity, one.days_left) for one in found.expired] == [
        ('L-OLD', 3, -5)]
    assert [(one.lot, one.quantity, one.days_left) for one in found.expiring] == [
        ('L-SOON', 5, 10)]
    assert [(one.reason, one.count) for one in found.inconsistencies] == [
        (InboundError.RESENT_WITH_DIFFERENCES, 1)]
    warehouse = found.occupancy[0]
    assert (warehouse.code, warehouse.locations) == ('A1', 6)
    assert warehouse.occupied >= 1 and warehouse.used_volume_pct > 0
    assert [aisle.aisle_number for aisle in warehouse.aisles] == [1]
    assert found.operators[0].user == VENDER and found.operators[0].days == 1
    assert found.expiry_warning_days == 30


def test_a_client_warns_with_its_own_days(db):
    '''Five days: the salt that expires in ten is no longer about to.'''
    _documents(db)
    db.add(ClientParameter(client = CLIENT, code = wms_indicators.EXPIRY_DAYS, value = '5'))
    db.flush()
    found = _indicators(db)
    assert (found.expiry_warning_days, found.expiring) == (5, [])


def test_the_indicators_refuse_reversed_dates_and_keep_to_the_facility(db):
    '''DATES_REVERSED; a clerk of another facility sees no warehouse and no truck.'''
    _documents(db)
    with pytest.raises(InvalidInputError) as reversed_days:
        _indicators(db, TODAY + timedelta(days = 1))
    assert reversed_days.value.detail == ReportError.DATES_REVERSED.value
    token = CALLER.set(Caller(email = 'almacen@proani.com.bo', sees_all = False,
                              facility_id = 999))
    try:
        found = _indicators(db)
    finally:
        CALLER.reset(token)
    assert (found.occupancy, found.receipts.documents, found.orders.documents) == ([], 0, 0)
