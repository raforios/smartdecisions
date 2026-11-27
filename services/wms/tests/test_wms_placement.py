'''
    Placing what was received, by itself.

    What they protect: a receipt into a warehouse in use is placed at once,
    as much as fits in each location, the same product beside itself and a
    new one in an empty location first; what finds no room waits with the
    receipt in progress; a receipt whose warehouse is not in use yet waits
    for it, and one call runs everything waiting once the warehouse is in
    use or has more room; the receipt's detail says where each part went.
    A receipt resent under VENDER's id with nothing different is a
    duplicate; with more it places the rest, with less it takes it back
    from the last locations; when what is left no longer covers it, it is
    refused and kept as an inconsistency.
'''
import pytest
from sqlalchemy import select

from core.exceptions import InvalidInputError
from models.wms_integration import Discrepancy
from schemas.wms import WmsError
from schemas.wms_inbound import InboundAccepted, InboundError, InboundStatus
from schemas.wms_layout import AisleIn, ElementIn, LayoutIn, LevelIn
from schemas.wms_outbound import OutboundIn, OutboundStatus
from services import wms, wms_inbound, wms_inbound_records, wms_layout, wms_layout_records
from services import wms_outbound, wms_placement, wms_stock
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    put_in_use
)
from tests.test_wms_inbound import VENDER, load_catalog, matched_warehouse, receipt

LEVEL = LevelIn(height_m = 1.5, capacity_weight_kg = 2000)


def _rack(
    types: dict[str, int],
    number: int,
    x: float
) -> ElementIn:
    return ElementIn(element_type_id = types['RACK'], aisle_key = 'a', number = number,
                     pos_x_m = x, pos_y_m = 8.8, width_m = 6, length_m = 1.2,
                     levels = [LEVEL, LEVEL, LEVEL])


def _layout(
    db,
    numbers: list[tuple[int, float]]
) -> LayoutIn:
    '''The aisle with racks of three levels, each by its number and where it starts.'''
    types = {one.code: one.element_type_id
             for one in wms_layout_records.list_element_types(db, CLIENT).items}
    return LayoutIn(aisles = [AisleIn(key = 'a', number = 1, pos_x_m = 2, pos_y_m = 10,
                                      width_m = 40, length_m = 3.5, bay_m = 6)],
                    elements = [_rack(types, number, x) for number, x in numbers])


def _current(
    db,
    warehouse_id: int
) -> LayoutIn:
    '''The warehouse's layout as the portal sends it back unchanged.'''
    layout = wms_layout.get_layout(db, CLIENT, warehouse_id)
    return LayoutIn.model_validate({
        'aisles': [{**one.model_dump(), 'key': str(one.aisle_id)} for one in layout.aisles],
        'elements': [{**one.model_dump(), 'aisle_key': str(one.aisle_id) if one.aisle_id else None,
                      'levels': [{'height_m': spot.height_m,
                                  'capacity_pallets': spot.capacity_pallets,
                                  'capacity_weight_kg': spot.capacity_weight_kg}
                                 for spot in one.locations]} for one in layout.elements]})


def _warehouse(
    db,
    in_use: bool = True
) -> tuple[int, list]:
    '''A1 with an aisle, two racks of three levels beside it, and the catalog.'''
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    load_catalog(db)
    warehouse_id = matched_warehouse(db, facility_id)
    layout = wms_layout.save_layout(db, CLIENT, warehouse_id, _layout(db, [(1, 2), (3, 20)]),
                                    MANAGER)
    if in_use:
        put_in_use(db, warehouse_id)
    return warehouse_id, layout.elements


def _receipt(
    db,
    quantity: float = 320,
    key: str = 'NI-000123',
    **line
) -> InboundAccepted:
    return wms_placement.receive_receipt(db, CLIENT, receipt(key, quantity, **line), VENDER)


def _held(
    db,
    warehouse_id: int
) -> dict[str, list[tuple[str, float]]]:
    return {one.code: [(item.sku, item.quantity) for item in one.items]
            for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}


def test_a_receipt_into_a_warehouse_in_use_is_placed_at_once(db):
    '''320 sacks, 49 per level (the weight limit): 294 on the two racks, 26 wait for room.'''
    warehouse_id, _ = _warehouse(db)
    accepted = _receipt(db)

    assert accepted.status is InboundStatus.IN_PROGRESS
    assert {code: items[0][1] for code, items in _held(db, warehouse_id).items()} == {
        f'A1P1R{rack}N{level}': 49 for rack in (1, 3) for level in (1, 2, 3)}
    line = wms_inbound_records.list_inbound(db, CLIENT, None).items[0].lines[0]
    assert (line.quantity_done, line.placements[0].code) == (294, 'A1P1R1N1')


def test_a_receipt_placed_whole_is_completed(db):
    '''Ten sacks: on R1 N1, COMPLETED, with its date.'''
    warehouse_id, _ = _warehouse(db)
    request_id = int(_receipt(db, 10).request_id)
    done = wms_inbound.inbound_status(db, CLIENT, request_id)
    assert (done.status, done.completed_at is not None) == (InboundStatus.COMPLETED, True)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 10)]}


def test_the_same_product_goes_beside_itself_and_a_new_one_to_an_empty_location(db):
    '''Sacks fill R1 N1; salt goes to the empty R1 N2; more sacks, to R1 N3 beside them.'''
    warehouse_id, _ = _warehouse(db)
    _receipt(db, 49, 'NI-1', lot = 'L-1')
    salt = receipt('NI-2', 10)
    salt.items[0].sku = 'SAL-MIN-25'
    wms_placement.receive_receipt(db, CLIENT, salt, VENDER)
    _receipt(db, 10, 'NI-3', lot = 'L-2', expiry_date = '20270110')
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 49)],
                                       'A1P1R1N2': [('SAL-MIN-25', 10)],
                                       'A1P1R1N3': [('NUT-GALL-40', 10)]}


def test_what_waits_for_its_warehouse_runs_in_one_call(db):
    '''Not in use: the receipt and the order wait; in use, one call places 98 and takes 30.'''
    warehouse_id, _ = _warehouse(db, in_use = False)
    request_id = int(_receipt(db, 98).request_id)
    order = wms_outbound.receive_outbound(db, CLIENT, OutboundIn.model_validate({
        'kind': 'SALIDA', 'Id': 'PD-1', 'document_date': '20261113', 'supplier': 'UNI01',
        'warhouseCode': '1', 'items': [{'sku': 'NUT-GALL-40', 'units': 30}]}), VENDER)
    listed = wms_inbound_records.list_inbound(db, CLIENT, warehouse_id).items[0]
    assert (order.status, listed.status, listed.warehouse_code, listed.vender_warehouse_code) == (
        OutboundStatus.RECEIVED, InboundStatus.RECEIVED, None, '1')
    with pytest.raises(InvalidInputError) as refused:
        wms_placement.run_waiting(db, CLIENT, warehouse_id, MANAGER)
    assert refused.value.detail == WmsError.WAREHOUSE_NOT_IN_USE.value

    put_in_use(db, warehouse_id)
    ran = wms_placement.run_waiting(db, CLIENT, warehouse_id, MANAGER)
    assert (ran.receipts, ran.orders, ran.waiting_room) == (1, 1, 0)
    assert wms_inbound.inbound_status(db, CLIENT, request_id).status is InboundStatus.COMPLETED
    assert wms_outbound.order_status(db, CLIENT, int(order.order_id)).status is \
        OutboundStatus.COMPLETED
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 68


def test_what_found_no_room_is_placed_once_the_warehouse_grows(db):
    '''26 sacks wait; a third rack is added and one call places them.'''
    warehouse_id, _ = _warehouse(db)
    request_id = int(_receipt(db).request_id)
    grown = _current(db, warehouse_id)
    rack = _layout(db, [(5, 30)]).elements[0]
    rack.aisle_key = grown.aisles[0].key
    grown.elements.append(rack)
    wms_layout.save_layout(db, CLIENT, warehouse_id, grown, MANAGER)
    ran = wms_placement.run_waiting(db, CLIENT, warehouse_id, MANAGER)
    assert (ran.receipts, ran.waiting_room) == (1, 0)
    assert wms_inbound.inbound_status(db, CLIENT, request_id).status is InboundStatus.COMPLETED
    assert _held(db, warehouse_id)['A1P1R5N1'] == [('NUT-GALL-40', 26)]


def test_a_receipt_resent_is_a_duplicate_or_replaces_it(db):
    '''The same again: DUPLICATE_REQUEST; 100: 40 more placed; 30: 70 taken back, the last first.'''
    warehouse_id, _ = _warehouse(db)
    first = _receipt(db, 60)
    again = _receipt(db, 60)
    assert (again.request_id, again.status, again.reason) == (
        first.request_id, InboundStatus.REJECTED, InboundError.DUPLICATE_REQUEST)

    grown = _receipt(db, 100)
    assert (grown.request_id, grown.replaced, grown.status) == (
        first.request_id, True, InboundStatus.COMPLETED)
    assert [(one.sku, one.lot, one.quantity_recorded, one.quantity_sent)
            for one in grown.differences] == [('NUT-GALL-40', 'L-2611-07', 60, 100)]
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 100

    shrunk = _receipt(db, 30)
    assert (shrunk.replaced, shrunk.status) == (True, InboundStatus.COMPLETED)
    assert _held(db, warehouse_id) == {'A1P1R1N1': [('NUT-GALL-40', 30)]}
    line = wms_inbound_records.list_inbound(db, CLIENT, None).items[0].lines[0]
    assert (line.quantity, line.quantity_done) == (30, 30)
    assert [(one.code, one.quantity) for one in line.placements] == [('A1P1R1N1', 30)]


def test_a_receipt_resent_as_another_document_is_refused_as_wrong(db):
    '''The same id with another product or supplier: DOCUMENT_MISMATCH, nothing kept.'''
    warehouse_id, _ = _warehouse(db)
    _receipt(db, 60)
    salt = receipt('NI-000123', 10)
    salt.items[0].sku = 'SAL-MIN-25'
    other = wms_placement.receive_receipt(db, CLIENT, salt, VENDER)
    stranger = receipt('NI-000123', 60)
    stranger.supplier = 'NES01'
    elsewhere = wms_placement.receive_receipt(db, CLIENT, stranger, VENDER)

    assert [(one.request_id, one.status, one.reason) for one in (other, elsewhere)] == [
        (None, InboundStatus.REJECTED, InboundError.DOCUMENT_MISMATCH)] * 2
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 60
    assert not db.scalars(select(Discrepancy)).all()


def test_a_receipt_lowered_below_what_went_out_is_an_inconsistency(db):
    '''60 placed, 50 taken out: lowering it to 5 would take back 55 of the 10 left; refused.'''
    warehouse_id, _ = _warehouse(db)
    _receipt(db, 60)
    wms_outbound.receive_outbound(db, CLIENT, OutboundIn.model_validate({
        'kind': 'SALIDA', 'Id': 'PD-1', 'document_date': '20261113', 'supplier': 'UNI01',
        'warhouseCode': '1', 'items': [{'sku': 'NUT-GALL-40', 'units': 50}]}), VENDER)
    refused = _receipt(db, 5)

    assert (refused.status, refused.reason, refused.replaced) == (
        InboundStatus.REJECTED, InboundError.STOCK_ALREADY_TAKEN, False)
    assert sum(items[0][1] for items in _held(db, warehouse_id).values()) == 10
    kept = db.scalars(select(Discrepancy)).one()
    assert (kept.reason, kept.inbound_request_id is not None, kept.received_by) == (
        InboundError.STOCK_ALREADY_TAKEN, True, VENDER)
    assert [(float(one.quantity_recorded), float(one.quantity_sent)) for one in kept.lines] == [
        (60, 5)]


def test_codes_are_ordered_as_people_read_them():
    '''A1P1R2 before A1P1R10, N2 before N10.'''
    codes = ['A1P1R10N1', 'A1P1R2N10', 'A1P1R2N2', 'A1X1']
    assert sorted(codes, key = wms.code_order) == [
        'A1P1R2N2', 'A1P1R2N10', 'A1P1R10N1', 'A1X1']
