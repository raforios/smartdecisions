'''
    Suggestions to reorganize a warehouse.

    What they protect: a product and lot spread over two locations comes
    together where it fits; the lot that expires first goes near the loading
    door and down to a first level; a nearly empty level goes into another that holds something; a
    location gives or takes, never both; what an order took out is not
    suggested.
'''
from datetime import date

from models.wms_stock import Movement
from schemas.wms_inbound import InboundIn
from schemas.wms_stock import MovementKind, SuggestionKind
from services import wms, wms_inbound, wms_layout, wms_outbound, wms_stock, wms_suggestions
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER
from tests.test_wms_openings import door_at
from tests.test_wms_outbound import order
from tests.test_wms_placement import _current, _warehouse


def _place(
    db,
    line: dict,
    where: list[tuple[str, float]]
) -> None:
    '''One line into VENDER's warehouse 1, standing where the warehouse moved it.'''
    key = f'NI-{len(where)}-{line["sku"]}-{line.get("lot")}'
    request_id = int(wms_inbound.receive_inbound(db, CLIENT, InboundIn.model_validate({
        'kind': 'INGRESO', 'Id': key, 'supplier': 'UNI01', 'warhouseCode': '1',
        'document_date': date(2026, 11, 17), 'items': [line]}), VENDER).request_id)
    entered = wms_inbound.find_request(db, CLIENT, request_id).lines[0]
    warehouse = wms.find_warehouse(db, CLIENT, 1)
    levels = {spot.level.label_id: spot.level.id
              for spot in wms_stock.spots_of(db, CLIENT, [warehouse])}
    db.add_all([Movement(client = CLIENT, kind = MovementKind.PUTAWAY,
                         product_id = entered.product_id, lot_id = entered.lot_id,
                         to_level_id = levels[label], quantity = quantity,
                         inbound_line_id = entered.id, created_by = MANAGER)
                for label, quantity in where])
    db.flush()


def _stocked(db) -> int:
    '''R1: 40 of L-1 on N1, 5 on N2, 10 of L-2 (expires first) on N3; R3 N2: 3 sacks of salt.'''
    warehouse_id, elements = _warehouse(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    gall = {'sku': 'NUT-GALL-40'}
    _place(db, {**gall, 'units': 45, 'lot': 'L-1', 'expiry_date': '2027-05-07'},
           [(rack1[0].label_id, 40), (rack1[1].label_id, 5)])
    _place(db, {**gall, 'units': 10, 'lot': 'L-2', 'expiry_date': '2027-01-10'},
           [(rack1[2].label_id, 10)])
    _place(db, {'sku': 'SAL-MIN-25', 'units': 3}, [(rack3[1].label_id, 3)])
    return warehouse_id


def test_three_kinds_of_suggestion_that_never_undo_each_other(db):
    '''Together, down to the first level, out of a nearly empty level; R1 N1 only takes.'''
    warehouse_id = _stocked(db)
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert [(one.kind, one.from_code, one.to_code, one.sku, one.lot, one.quantity)
            for one in found] == [
        (SuggestionKind.CONSOLIDATE, 'A1P1R1N2', 'A1P1R1N1', 'NUT-GALL-40', 'L-1', 5),
        (SuggestionKind.EXPIRY_NEAR_DOOR, 'A1P1R1N3', 'A1P1R3N1', 'NUT-GALL-40', 'L-2', 10),
        (SuggestionKind.NEARLY_EMPTY, 'A1P1R3N2', 'A1P1R1N1', 'SAL-MIN-25', None, 3)]


def test_what_an_order_took_out_is_not_suggested(db):
    '''An order takes the 10 of L-2 out: nothing is suggested from where they were.'''
    warehouse_id = _stocked(db)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 10), VENDER)
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert 'A1P1R1N3' not in {one.from_code for one in found}


def test_a_location_that_takes_counts_what_the_earlier_suggestions_bring(db):
    '''R1 N1 has 392 kg free: 5 sacks of feed (201 kg) leave too little for 8 of salt (201 kg).'''
    warehouse_id, elements = _warehouse(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    _place(db, {'sku': 'NUT-GALL-40', 'units': 45, 'lot': 'L-1',
                'expiry_date': '2027-05-07'}, [(rack1[0].label_id, 40), (rack1[1].label_id, 5)])
    _place(db, {'sku': 'SAL-MIN-25', 'units': 8}, [(rack3[1].label_id, 8)])
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert [(one.from_code, one.to_code, one.quantity) for one in found
            if one.to_code == 'A1P1R1N1'] == [('A1P1R1N2', 'A1P1R1N1', 5)]


def test_what_expires_first_goes_to_the_location_nearest_the_loading_door(db):
    '''
        L-2 expires first and stands on R1 N1, far from a door in front of R3:
        it goes to R3 N1. Without the door it stays, already on a first level.
    '''
    warehouse_id, elements = _warehouse(db)
    _place(db, {'sku': 'NUT-GALL-40', 'units': 10, 'lot': 'L-2', 'expiry_date': '2027-01-10'},
           [(elements[0].locations[0].label_id, 10)])
    assert not wms_suggestions.suggestions(db, CLIENT, warehouse_id).items

    layout = _current(db, warehouse_id)
    layout.openings = [door_at(wms_layout.get_layout(db, CLIENT, warehouse_id).plan.outline, 23)]
    wms_layout.save_layout(db, CLIENT, warehouse_id, layout, MANAGER)
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert [(one.kind, one.from_code, one.to_code, one.quantity) for one in found] == [
        (SuggestionKind.EXPIRY_NEAR_DOOR, 'A1P1R1N1', 'A1P1R3N1', 10)]
