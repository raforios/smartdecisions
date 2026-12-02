'''
    The initial load of a warehouse that already works.

    What they protect: a receipt VENDER marks as the initial load is never
    placed by itself and waits to place; what the walk finds comes off it,
    the rest beyond is a surplus, and the receipt completes once nothing is
    left; an order meanwhile takes what is placed first and the rest from
    what is still to place, with no location; the progress says per
    product and lot what VENDER sent, what was found, what went out, what
    is still to place and the surplus; a surplus goes only when confirmed;
    what was registered by mistake is taken back, never beyond what was
    found there nor what the location still holds; a resend cannot lower
    it below what was found.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from schemas.wms_inbound import InboundError, InboundIn, InboundStatus
from schemas.wms_initial_load import FoundIn, FoundItem, LoadError
from schemas.wms_outbound import OutboundStatus
from schemas.wms_stock import MoveError
from services import wms, wms_initial_load, wms_inbound, wms_inbound_records, wms_outbound
from services import wms_outbound_records
from services import wms_placement, wms_stock
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt
from tests.test_wms_outbound import order
from tests.test_wms_placement import _held, _warehouse

WALKER = 'operario@proani.com.bo'


def _load(
    db,
    quantity: float,
    reference: str = 'CI-1'
) -> InboundIn:
    '''VENDER's initial load: chicken feed of lot L-2611-07, sent and accepted.'''
    data = InboundIn.model_validate({**receipt(reference, quantity).model_dump(),
                                     'initial_load': True})
    return wms_placement.receive_receipt(db, CLIENT, data, VENDER)


def _label(
    db,
    code: str
) -> str:
    '''The label of a location of warehouse 1, by its code.'''
    warehouse = wms.find_warehouse(db, CLIENT, 1)
    return next(spot.level.label_id for spot in wms_stock.spots_of(db, CLIENT, [warehouse])
                if spot.code == code)


def _found(
    db,
    code: str,
    units: float,
    **changes
):
    data = FoundIn(**{'label_id': _label(db, code), 'sku': 'NUT-GALL-40', 'lot': 'L-2611-07',
                      'units': units, **changes})
    return wms_initial_load.register_found(db, CLIENT, data, WALKER)


def test_the_walk_takes_the_initial_load_off_what_is_to_place(db):
    '''100 sent: nothing placed; 60 and 50 found: 40 then nothing to place, 10 surplus.'''
    warehouse_id, _ = _warehouse(db)
    accepted = _load(db, 100)
    assert (accepted.status, _held(db, warehouse_id)) == (InboundStatus.RECEIVED, {})

    first = _found(db, 'A1P1R1N1', 60)
    assert (first.code, first.quantity, first.to_place, first.surplus) == ('A1P1R1N1', 60, 40, 0)
    second = _found(db, 'A1P1R1N2', 50, confirm_surplus = True)
    assert (second.to_place, second.surplus) == (0, 10)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 60)],
                                       'A1P1R1N2': [('NUT-GALL-40', 50)]}
    status = wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id))
    assert status.status is InboundStatus.COMPLETED

    progress = wms_initial_load.initial_load(db, CLIENT, warehouse_id)
    assert (progress.expected, progress.found, progress.to_place, progress.surplus) == (
        100, 110, 0, 10)
    assert [(one.sku, one.lot, one.expected, one.found) for one in progress.lines] == [
        ('NUT-GALL-40', 'L-2611-07', 100, 110)]
    lowered = _load(db, 50)
    assert (lowered.status, lowered.reason) == (
        InboundStatus.REJECTED, InboundError.STOCK_ALREADY_TAKEN)


def test_the_initial_load_is_listed_as_such_and_nothing_places_it_but_the_walk(db):
    '''Listed among the receipts as the initial load; what waits runs and leaves it to place.'''
    warehouse_id, _ = _warehouse(db)
    _load(db, 100)
    wms_placement.run_waiting(db, CLIENT, warehouse_id, MANAGER)
    listed = wms_inbound_records.list_inbound(db, CLIENT, warehouse_id).items
    assert [(one.initial_load, one.status) for one in listed] == [(True, InboundStatus.RECEIVED)]
    assert _held(db, warehouse_id) == {}


def test_an_order_during_the_walk_takes_what_is_placed_and_then_what_is_to_place(db):
    '''30 found of 100: an order of 50 takes the 30 from R1 N1 and 20 with no location.'''
    warehouse_id, _ = _warehouse(db)
    _load(db, 100)
    _found(db, 'A1P1R1N1', 30)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 50), VENDER)

    assert accepted.status is OutboundStatus.COMPLETED
    guide = wms_outbound_records.list_outbound(db, CLIENT, None).items[0].lines[0].locations
    assert [(one.code, one.quantity, one.to_place) for one in guide] == [
        ('A1P1R1N1', 30, False), ('', 20, True)]
    assert _held(db, warehouse_id) == {}
    progress = wms_initial_load.initial_load(db, CLIENT, warehouse_id)
    assert (progress.found, progress.taken_out, progress.to_place, progress.surplus) == (
        30, 20, 50, 0)


def test_what_vender_did_not_send_is_registered_as_a_difference(db):
    '''A lot and a product VENDER never sent: each found where it stands, all of it surplus.'''
    _warehouse(db)
    _load(db, 100)
    other_lot = _found(db, 'A1P1R1N1', 8, lot = 'L-OTRO', confirm_surplus = True)
    other_product = _found(db, 'A1P1R1N2', 3, sku = 'SAL-MIN-25', lot = None,
                           confirm_surplus = True)

    assert (other_lot.quantity, other_lot.to_place, other_lot.surplus) == (8, 0, 8)
    assert (other_product.quantity, other_product.surplus) == (3, 3)
    progress = wms_initial_load.initial_load(db, CLIENT, 1)
    figures = {(one.sku, one.lot): (one.expected, one.found, one.surplus) for one in progress.lines}
    assert figures == {
        ('NUT-GALL-40', 'L-2611-07'): (100, 0, 0), ('NUT-GALL-40', 'L-OTRO'): (0, 8, 8),
        ('SAL-MIN-25', None): (0, 3, 3)}


def test_what_cannot_be_registered_is_refused(db):
    '''No initial load, no quantity, an unknown product or location.'''
    _warehouse(db)
    with pytest.raises(InvalidInputError) as no_load:
        _found(db, 'A1P1R1N1', 5)
    assert no_load.value.detail == LoadError.NO_INITIAL_LOAD.value
    _load(db, 10)
    with pytest.raises(InvalidInputError) as nothing:
        _found(db, 'A1P1R1N1', 0)
    assert nothing.value.detail == LoadError.QUANTITY_REQUIRED.value
    with pytest.raises(RegisterNotFoundError) as unknown:
        wms_initial_load.register_found(db, CLIENT, FoundIn(
            label_id = _label(db, 'A1P1R1N1'), sku = 'NO-EXISTE', units = 1), WALKER)
    assert unknown.value.detail == MoveError.PRODUCT_NOT_FOUND.value
    with pytest.raises(RegisterNotFoundError) as nowhere:
        wms_initial_load.register_found(db, CLIENT, FoundIn(
            label_id = 'NO-EXISTE', sku = 'NUT-GALL-40', units = 1), MANAGER)
    assert nowhere.value.detail == MoveError.LOCATION_NOT_FOUND.value


def test_a_surplus_goes_only_when_confirmed(db):
    '''10 sent: 1280 is refused as it comes, and registered once the walker confirms it.'''
    warehouse_id, _ = _warehouse(db)
    _load(db, 10)
    with pytest.raises(InvalidInputError) as unconfirmed:
        _found(db, 'A1P1R1N1', 1280)
    assert unconfirmed.value.detail == LoadError.SURPLUS_NOT_CONFIRMED.value
    assert wms_initial_load.initial_load(db, CLIENT, warehouse_id).found == 0

    confirmed = _found(db, 'A1P1R1N1', 1280, confirm_surplus = True)
    assert (confirmed.to_place, confirmed.surplus) == (0, 1270)


def _take_back(
    db,
    code: str,
    units: float,
    **changes
):
    data = FoundItem(**{'label_id': _label(db, code), 'sku': 'NUT-GALL-40', 'lot': 'L-2611-07',
                        'units': units, **changes})
    return wms_initial_load.take_back_found(db, CLIENT, data, WALKER)


def test_what_was_registered_by_mistake_is_taken_back_to_place_again(db):
    '''100 sent, 130 found in R1 N1: 40 back takes the surplus and 10 to place again.'''
    warehouse_id, _ = _warehouse(db)
    accepted = _load(db, 100)
    _found(db, 'A1P1R1N1', 130, confirm_surplus = True)

    back = _take_back(db, 'A1P1R1N1', 40)
    assert (back.quantity, back.to_place, back.surplus) == (40, 10, 0)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 90)]}
    progress = wms_initial_load.initial_load(db, CLIENT, warehouse_id)
    assert (progress.found, progress.to_place, progress.surplus) == (90, 10, 0)
    status = wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id))
    assert status.status is InboundStatus.IN_PROGRESS

    again = _found(db, 'A1P1R1N2', 10)
    assert (again.to_place, again.surplus) == (0, 0)
    assert wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id)).status is (
        InboundStatus.COMPLETED)


def test_nothing_is_taken_back_beyond_what_was_found_or_is_still_there(db):
    '''30 found in R1 N1: 31 is more than found; after an order of 20, 15 is no longer there.'''
    _warehouse(db)
    _load(db, 100)
    _found(db, 'A1P1R1N1', 30)
    with pytest.raises(InvalidInputError) as beyond:
        _take_back(db, 'A1P1R1N1', 31)
    assert beyond.value.detail == LoadError.MORE_THAN_FOUND.value
    with pytest.raises(InvalidInputError) as elsewhere:
        _take_back(db, 'A1P1R1N2', 1)
    assert elsewhere.value.detail == LoadError.MORE_THAN_FOUND.value

    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 20), VENDER)
    with pytest.raises(InvalidInputError) as gone:
        _take_back(db, 'A1P1R1N1', 15)
    assert gone.value.detail == MoveError.STOCK_NOT_HERE.value
