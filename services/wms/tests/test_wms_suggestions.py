'''
    Suggestions to reorganize a warehouse.

    What they protect: a product and lot spread over two locations comes
    together where it fits; the lot that expires first comes down to a first
    level; a nearly empty level goes into another that holds something; a
    location gives or takes, never both; what an order set aside is not
    suggested.
'''
from datetime import date

from schemas.wms_inbound import InboundIn
from schemas.wms_stock import Allocation, PlacementIn, SuggestionKind
from services import wms_inbound, wms_outbound, wms_placement, wms_suggestions
from tests.layout_fixtures import CLIENT, MANAGER, _database  # pylint: disable=unused-import
from tests.test_wms_inbound import VENDER
from tests.test_wms_outbound import order
from tests.test_wms_placement import _warehouse


def _place(
    db,
    line: dict,
    where: list[tuple[str, float]]
) -> None:
    '''Receives one line in Cochabamba and places it where asked.'''
    key = f'NI-{len(where)}-{line["sku"]}-{line.get("lot")}'
    request_id = int(wms_inbound.receive_inbound(db, CLIENT, InboundIn.model_validate({
        'kind': 'RECEIPT', 'city': 'Cochabamba', 'reference': key,
        'document_date': date(2026, 11, 17), 'lines': [line]}), key, VENDER).request_id)
    wms_placement.place(db, CLIENT, request_id, PlacementIn(line_number = 1, allocations = [
        Allocation(label_id = label, quantity = quantity) for label, quantity in where]), MANAGER)


def _stocked(db) -> int:
    '''R1: 40 of L-1 on N1, 5 on N2, 10 of L-2 (expires first) on N3; R3 N2: 3 sacks of salt.'''
    warehouse_id, elements = _warehouse(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    gall = {'sku': 'NUT-GALL-40', 'unit': 'SACO'}
    _place(db, {**gall, 'quantity': 45, 'lot': 'L-1', 'expiry_date': '2027-05-07'},
           [(rack1[0].label_id, 40), (rack1[1].label_id, 5)])
    _place(db, {**gall, 'quantity': 10, 'lot': 'L-2', 'expiry_date': '2027-01-10'},
           [(rack1[2].label_id, 10)])
    _place(db, {'sku': 'SAL-MIN-25', 'unit': 'SACO', 'quantity': 3}, [(rack3[1].label_id, 3)])
    return warehouse_id


def test_three_kinds_of_suggestion_that_never_undo_each_other(db):
    '''Together, down to the first level, out of a nearly empty level; R1 N1 only takes.'''
    warehouse_id = _stocked(db)
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert [(one.kind, one.from_code, one.to_code, one.sku, one.lot, one.quantity)
            for one in found] == [
        (SuggestionKind.CONSOLIDATE, 'A1P1R1N2', 'A1P1R1N1', 'NUT-GALL-40', 'L-1', 5),
        (SuggestionKind.EXPIRY_LOW, 'A1P1R1N3', 'A1P1R3N1', 'NUT-GALL-40', 'L-2', 10),
        (SuggestionKind.NEARLY_EMPTY, 'A1P1R3N2', 'A1P1R1N1', 'SAL-MIN-25', None, 3)]


def test_what_an_order_set_aside_is_not_suggested(db):
    '''An order takes the 10 of L-2: they stay where they are.'''
    warehouse_id = _stocked(db)
    wms_outbound.receive_outbound(db, CLIENT, order('PD-1', 10), 'PD-1', VENDER)
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert 'A1P1R1N3' not in {one.from_code for one in found}


def test_a_location_that_takes_counts_what_the_earlier_suggestions_bring(db):
    '''R1 N1 has room for 360 kg: 5 sacks of feed (200 kg) leave none for 7 of salt (175 kg).'''
    warehouse_id, elements = _warehouse(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    _place(db, {'sku': 'NUT-GALL-40', 'unit': 'SACO', 'quantity': 45, 'lot': 'L-1',
                'expiry_date': '2027-05-07'}, [(rack1[0].label_id, 40), (rack1[1].label_id, 5)])
    _place(db, {'sku': 'SAL-MIN-25', 'unit': 'SACO', 'quantity': 7}, [(rack3[1].label_id, 7)])
    found = wms_suggestions.suggestions(db, CLIENT, warehouse_id).items
    assert [(one.from_code, one.to_code, one.quantity) for one in found
            if one.to_code == 'A1P1R1N1'] == [('A1P1R1N2', 'A1P1R1N1', 5)]
