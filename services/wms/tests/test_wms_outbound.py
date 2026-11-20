'''
    Dispatch orders from VENDER.

    What they protect: an order is accepted with the lines whose product is
    in the catalog and of its supplier, never from a warehouse not for sale,
    and set aside at once, the lot asked for first and then the oldest
    expiry, never counting twice on the same stock; a lot short is served
    from another and VENDER is told which; what is not in stock yet waits,
    is set aside as soon as it is placed, the oldest order first, and keeps
    the order open while a receipt still brings it, never an inventory break
    before the order closes short; the pick is recorded product by product
    out of the locations set aside, or out of another that holds the product
    free, and the order ends completed or short.
'''
from datetime import date

import pytest

from core.exceptions import InvalidInputError, RegisterNotFoundError
from models.wms_stock import Movement
from schemas.wms_inbound import InboundError
from schemas.wms_outbound import INVENTORY_BREAK, OutboundError, OutboundIn, OutboundStatus
from schemas.wms_outbound import LotPart, PickIn
from schemas.wms_stock import Allocation, MovementKind, PlacementIn
from services import wms_inbound, wms_outbound, wms_outbound_records, wms_placement, wms_stock
from services import wms_vender
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER, receipt, vender_warehouses
from tests.test_wms_placement import _warehouse


def _stock(db) -> tuple[int, list]:
    '''Lot L-1 (expires May): 49 on R1 N1 and N2; lot L-2 (expires January): 20 on R3 N1.'''
    warehouse_id, elements = _warehouse(db)
    first = int(wms_inbound.receive_inbound(db, CLIENT, receipt('NI-1', 98, lot = 'L-1'),
                                            'NI-1', VENDER).request_id)
    second = int(wms_inbound.receive_inbound(
        db, CLIENT, receipt('NI-2', 20, lot = 'L-2', expiry_date = date(2027, 1, 10)),
        'NI-2', VENDER).request_id)
    rack1, rack3 = elements[0].locations, elements[1].locations
    wms_placement.place(db, CLIENT, first, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = rack1[0].label_id, quantity = 49),
        Allocation(label_id = rack1[1].label_id, quantity = 49)]), MANAGER)
    wms_placement.place(db, CLIENT, second, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = rack3[0].label_id, quantity = 20)]), MANAGER)
    return warehouse_id, elements


def order(
    number: str,
    quantity: float,
    sku: str = 'NUT-GALL-40',
    **line
) -> OutboundIn:
    '''An order of sacks out of VENDER's warehouse 1; the number as its note.'''
    return OutboundIn.model_validate({
        'kind': 'SALIDA', 'document_date': '20261113', 'supplier': 'UNI01', 'warhouseCode': '1',
        'description': number, 'items': [{'sku': sku, 'units': quantity, **line}]})


def test_an_order_is_set_aside_oldest_expiry_first(db):
    '''60 sacks: the 20 of January first, then 40 of May from the location holding least.'''
    _stock(db)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), 'PD-1', VENDER)
    listed = wms_outbound_records.list_outbound(db, CLIENT, None).items[0]

    assert accepted.status is OutboundStatus.RECEIVED and not listed.inventory_break
    assert [(one.code, one.lot, one.quantity) for one in listed.lines[0].locations] == [
        ('A1P1R3N1', 'L-2', 20), ('A1P1R1N1', 'L-1', 40)]
    again = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), 'PD-1', VENDER)
    assert again.order_id == accepted.order_id


def test_what_is_not_in_stock_waits_without_a_break(db):
    '''After 60, 100 more find 58: 42 wait, no break; a SKU out of the catalog is set aside.'''
    _stock(db)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), 'PD-1', VENDER)
    second = wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 100), 'PD-2', VENDER)
    unknown = wms_outbound.receive_outbound(db, CLIENT, order('PD-3', 5, 'NO-EXISTE'), 'PD-3',
                                            VENDER)

    status = wms_outbound.order_status(db, CLIENT, int(second.order_id))
    listed = wms_outbound_records.list_outbound(db, CLIENT, None).items[0]
    assert (status.reason, status.lines[0].shortage, listed.inventory_break) == (None, 42, False)
    assert (unknown.order_id, unknown.status, unknown.lines_rejected[0].reason) == (
        None, OutboundStatus.REJECTED, InboundError.PRODUCT_NOT_IN_CATALOG)


def test_an_order_waiting_is_set_aside_when_its_receipt_is_placed(db):
    '''Two orders before the receipt of 98: placing 49 serves the older; the rest, the newer.'''
    _, elements = _warehouse(db)
    receipt_id = int(wms_inbound.receive_inbound(db, CLIENT, receipt('NI-1', 98, lot = 'L-1'),
                                                 'NI-1', VENDER).request_id)
    older = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 40), 'PD-1',
                                              VENDER).order_id)
    newer = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-2', 50), 'PD-2',
                                              VENDER).order_id)
    assert wms_outbound.order_status(db, CLIENT, older).lines[0].shortage == 40
    rack = elements[0].locations
    wms_placement.place(db, CLIENT, receipt_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = rack[0].label_id, quantity = 49)]), MANAGER)

    assert [wms_outbound.order_status(db, CLIENT, one).lines[0].shortage
            for one in (older, newer)] == [0, 41]
    wms_placement.place(db, CLIENT, receipt_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = rack[1].label_id, quantity = 49)]), MANAGER)
    status = wms_outbound.order_status(db, CLIENT, newer)
    assert (status.reason, status.lines[0].shortage) == (None, 0)


def test_an_order_stays_open_while_its_receipt_is_being_placed(db):
    '''50 asked, 20 placed of a receipt of 98: picking the 20 leaves it in progress, not short.'''
    _, elements = _warehouse(db)
    receipt_id = int(wms_inbound.receive_inbound(db, CLIENT, receipt('NI-1', 98, lot = 'L-1'),
                                                 'NI-1', VENDER).request_id)
    order_id = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 50), 'PD-1',
                                                 VENDER).order_id)
    wms_placement.place(db, CLIENT, receipt_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = elements[0].locations[0].label_id, quantity = 20)]), MANAGER)
    part = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1), MANAGER)

    assert (part.status, part.reason, part.lines[0].shortage) == (
        OutboundStatus.IN_PROGRESS, None, 30)


def test_the_pick_sets_aside_stock_already_free(db):
    '''Stock already in place for both lines is set aside on the first pick: the order goes on.'''
    _warehouse(db)
    two = OutboundIn.model_validate({
        'kind': 'SALIDA', 'document_date': '20261113', 'supplier': 'UNI01', 'warhouseCode': '1',
        'description': 'PD-1', 'items': [{'sku': 'NUT-GALL-40', 'units': 10},
                                         {'sku': 'SAL-MIN-25', 'units': 5}]})
    order_id = int(wms_outbound.receive_outbound(db, CLIENT, two, 'PD-1', VENDER).order_id)
    found = wms_outbound.find_order(db, CLIENT, order_id)
    level = wms_stock.spots_of(db, CLIENT, [found.warehouse])[0].level
    for line in found.lines:
        db.add(Movement(client = CLIENT, kind = MovementKind.PUTAWAY, product_id = line.product_id,
                        to_level_id = level.id, quantity = 10, created_by = MANAGER))
    db.flush()
    first = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1), MANAGER)

    assert (first.status, first.reason) == (OutboundStatus.IN_PROGRESS, None)
    assert [line.shortage for line in first.lines] == [0, 0]
    done = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 2), MANAGER)
    assert (done.status, [line.quantity_done for line in done.lines]) == (
        OutboundStatus.COMPLETED, [10, 5])


def test_the_pick_takes_out_what_was_set_aside(db):
    '''PD-1 picked whole: COMPLETED, R3 N1 empty, R1 N1 with 9 left.'''
    warehouse_id, _ = _stock(db)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 60), 'PD-1', VENDER)
    done = wms_outbound.pick(db, CLIENT, int(accepted.order_id), PickIn(line_number = 1), MANAGER)

    assert done.status is OutboundStatus.COMPLETED and done.lines[0].quantity_done == 60
    left = {one.code: one.items[0].quantity
            for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}
    assert left == {'A1P1R1N1': 9, 'A1P1R1N2': 49}
    with pytest.raises(InvalidInputError) as closed:
        wms_outbound.pick(db, CLIENT, int(accepted.order_id), PickIn(line_number = 1), MANAGER)
    assert closed.value.detail == OutboundError.ORDER_CLOSED.value


def test_a_short_order_is_picked_in_parts_and_ends_short(db):
    '''130 asked, 118 in stock: 12 short; picked in two parts, the order ends SHORT.'''
    _stock(db)
    accepted = wms_outbound.receive_outbound(db, CLIENT, order('PD-4', 130), 'PD-4', VENDER)
    order_id = int(accepted.order_id)
    part = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1, quantity = 10), MANAGER)
    assert part.status is OutboundStatus.IN_PROGRESS and part.lines[0].quantity_done == 10
    with pytest.raises(InvalidInputError) as beyond:
        wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1, quantity = 109), MANAGER)
    assert beyond.value.detail == OutboundError.PICK_EXCEEDS_RESERVED.value
    short = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1), MANAGER)
    assert (short.status, short.reason, short.lines[0].shortage) == (
        OutboundStatus.SHORT, INVENTORY_BREAK, 12)


def test_a_lot_short_is_served_from_another_and_vender_is_told(db):
    '''100 of L-1, which has 98, though L-2 expires first: 2 of L-2, named in the status.'''
    _stock(db)
    accepted = wms_outbound.receive_outbound(
        db, CLIENT, order('PD-5', 100, lote = 'L-1', expiration = '20270507'), 'PD-5', VENDER)
    status = wms_outbound.order_status(db, CLIENT, int(accepted.order_id))

    assert (status.reason, status.lines[0].shortage) == (None, 0)
    assert status.lines[0].other_lots == [LotPart(lot = 'L-2', expiry_date = date(2027, 1, 10),
                                                  quantity = 2)]
    mismatch = wms_outbound.receive_outbound(
        db, CLIENT, order('PD-6', 1, lote = 'L-2', expiration = '20270111'), 'PD-6', VENDER)
    assert mismatch.lines_rejected[0].reason == InboundError.EXPIRY_MISMATCH


def test_no_order_comes_out_of_a_warehouse_not_for_sale(db):
    '''VENDER marks warehouse 1 as not for sale: its orders are refused whole.'''
    _stock(db)
    wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(
        {'Id': 1, 'code': '1', 'description': 'Almacen Central', 'sale': False}), VENDER)
    refused = wms_outbound.receive_outbound(db, CLIENT, order('PD-7', 5), 'PD-7', VENDER)
    assert (refused.order_id, refused.status, refused.reason) == (
        None, OutboundStatus.REJECTED, InboundError.WAREHOUSE_NOT_FOR_SALE)


def test_the_pick_may_take_from_another_location(db):
    '''30 set aside on R3 N1 and R1 N1; 10 taken from R1 N2 by its label, freed from R1 N1.'''
    warehouse_id, elements = _stock(db)
    order_id = int(wms_outbound.receive_outbound(db, CLIENT, order('PD-8', 30), 'PD-8',
                                                 VENDER).order_id)
    for where, error, kind in (('A1P1R9N9', OutboundError.LOCATION_NOT_FOUND,
                                RegisterNotFoundError),
                               ('a1p1r3n3', OutboundError.LOCATION_LACKS_PRODUCT,
                                InvalidInputError)):
        with pytest.raises(kind) as refused:
            wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1, from_location = where),
                              MANAGER)
        assert refused.value.detail == error.value
    wms_outbound.pick(db, CLIENT, order_id, PickIn(
        line_number = 1, quantity = 10, from_location = elements[0].locations[1].label_id),
        MANAGER)

    def left() -> dict[str, float]:
        return {one.code: one.items[0].quantity
                for one in wms_stock.warehouse_stock(db, CLIENT, warehouse_id).locations}

    assert left() == {'A1P1R1N1': 49, 'A1P1R1N2': 39, 'A1P1R3N1': 20}
    done = wms_outbound.pick(db, CLIENT, order_id, PickIn(line_number = 1), MANAGER)
    assert done.status is OutboundStatus.COMPLETED
    assert left() == {'A1P1R1N1': 49, 'A1P1R1N2': 39}
