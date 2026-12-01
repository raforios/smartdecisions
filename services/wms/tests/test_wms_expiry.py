'''
    How near what a location holds is to expiring.

    What they protect: each company keeps its own two ranges (90 and 30 days
    until it sets them), never out of order; a location shows the light of
    its lot that expires first, red for what already expired, none without a
    date; the stock of a warehouse carries each location's light and the
    ranges it came from.
'''
from datetime import date

import pytest

from core.exceptions import InvalidInputError
from schemas.wms_stock import ExpiryError, ExpiryLight, ExpiryRanges
from services import wms_expiry, wms_stock
from tests.layout_fixtures import CLIENT, OTHER_CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_outbound import _stock

DAY = date(2026, 12, 1)
RANGES = ExpiryRanges(green_days = 90, red_days = 30)


def test_the_light_comes_from_the_lot_that_expires_first():
    '''Beyond 90 green, 31 to 90 yellow, 30 or fewer red, expired red, no date none.'''
    def light(*days_left: int | None) -> ExpiryLight | None:
        return wms_expiry.expiry_light(
            [None if left is None else date.fromordinal(DAY.toordinal() + left)
             for left in days_left], RANGES, DAY)

    assert light(91) is ExpiryLight.GREEN
    assert light(90) is light(31) is ExpiryLight.YELLOW
    assert light(30) is light(0) is light(-5) is ExpiryLight.RED
    assert light(200, 20) is ExpiryLight.RED
    assert light(None, 120) is ExpiryLight.GREEN
    assert light(None) is None and light() is None


def test_each_company_keeps_its_own_ranges_in_order(db):
    '''90 and 30 until it sets them; its own after, not another's; red below green.'''
    assert wms_expiry.expiry_ranges(db, CLIENT) == RANGES
    kept = wms_expiry.save_expiry_ranges(db, CLIENT, ExpiryRanges(green_days = 60,
                                                                   red_days = 15))
    assert wms_expiry.expiry_ranges(db, CLIENT) == kept
    wms_expiry.save_expiry_ranges(db, CLIENT, ExpiryRanges(green_days = 120, red_days = 45))
    assert wms_expiry.expiry_ranges(db, CLIENT) == ExpiryRanges(green_days = 120, red_days = 45)
    assert wms_expiry.expiry_ranges(db, OTHER_CLIENT) == RANGES

    with pytest.raises(InvalidInputError) as refused:
        wms_expiry.save_expiry_ranges(db, CLIENT, ExpiryRanges(green_days = 30, red_days = 30))
    assert refused.value.detail == ExpiryError.RANGES_OUT_OF_ORDER.value


def test_the_stock_carries_each_locations_light(
    db,
    monkeypatch
):
    '''Today fixed: L-1 (in May) green on N1 and N2, L-2 (40 days left) yellow on N3.'''
    monkeypatch.setattr(wms_stock, 'today', lambda: DAY)
    warehouse_id, _ = _stock(db)
    stock = wms_stock.warehouse_stock(db, CLIENT, warehouse_id)
    lights = {one.code: one.expiry_light for one in stock.locations}

    assert stock.expiry_ranges == RANGES
    assert lights == {'A1P1R1N1': ExpiryLight.GREEN, 'A1P1R1N2': ExpiryLight.GREEN,
                      'A1P1R1N3': ExpiryLight.YELLOW}
