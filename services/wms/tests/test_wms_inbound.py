'''
    Receipts from VENDER and the products they describe.

    What they protect: a receipt is accepted for a city where the client has
    a facility, with its product and presentations created and then updated
    by the next message; a resend under the same key records nothing, and
    another message under it is refused; a line without what its product
    requires is refused; VENDER reads the status, never where it went.
'''
from datetime import date

import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms_inbound import InboundError, InboundIn, InboundKind, InboundStatus
from services import wms, wms_inbound, wms_inbound_records
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in
)

VENDER = 'vender@proani.com.bo'


def receipt(
    reference: str = 'NI-000123',
    quantity: float = 320,
    **changes
) -> InboundIn:
    '''A receipt of chicken feed in sacks, as the contract's example.'''
    line = {
        'product': {
            'sku': 'NUT-GALL-40', 'description': 'Alimento balanceado gallinas ponedoras 40 kg',
            'category': 'Avícola', 'brand': 'PROANI', 'tracks_lot': True, 'tracks_expiry': True,
            'base_unit': 'SACO',
            'presentations': [
                {'unit': 'SACO', 'factor': 1, 'length_cm': 80, 'width_cm': 50, 'height_cm': 15,
                 'weight_kg': 40.2},
                {'unit': 'PALET', 'factor': 40, 'length_cm': 120, 'width_cm': 100,
                 'height_cm': 165, 'weight_kg': 1630}]},
        'unit': 'SACO', 'quantity': quantity, 'lot': 'L-2611-07',
        'expiry_date': date(2027, 5, 7)}
    line.update(changes)
    return InboundIn.model_validate({'kind': InboundKind.RECEIPT, 'city': ' cochabamba ',
                                     'reference': reference, 'document_date': date(2026, 11, 12),
                                     'supplier': {'code': 'P-0045', 'name': 'Molinos del Valle'},
                                     'lines': [line]})


def test_a_receipt_waits_in_its_city_with_its_product(db):
    '''Accepted for Cochabamba, the product and its two presentations on record.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    accepted = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)

    assert (accepted.status, accepted.lines_received) == (InboundStatus.RECEIVED, 1)
    listed = wms_inbound_records.list_inbound(db, CLIENT, 'Cochabamba').items
    assert [(one.reference, one.supplier_name) for one in listed] == [
        ('NI-000123', 'Molinos del Valle')]
    product = wms_inbound.list_products(db, CLIENT).items[0]
    assert [(one.unit, one.factor) for one in product.presentations] == [('SACO', 1), ('PALET', 40)]
    status = wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id))
    assert [(one.sku, one.lot, one.quantity, one.quantity_done) for one in status.lines] == [
        ('NUT-GALL-40', 'L-2611-07', 320, 0)]
    with pytest.raises(RegisterNotFoundError) as foreign:
        wms_inbound.inbound_status(db, OTHER_CLIENT, int(accepted.request_id))
    assert foreign.value.detail == InboundError.REQUEST_NOT_FOUND.value


def test_a_resend_records_nothing_and_another_message_is_refused(db):
    '''Same key and body: same answer; same key, other body: DUPLICATE_REQUEST.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    first = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    again = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    assert again.request_id == first.request_id
    assert len(wms_inbound_records.list_inbound(db, CLIENT, None).items) == 1
    with pytest.raises(RegisterAlreadyExistsError) as other:
        wms_inbound.receive_inbound(db, CLIENT, receipt(quantity = 10), 'NI-000123', VENDER)
    assert other.value.detail == InboundError.DUPLICATE_REQUEST.value


def test_the_next_message_updates_the_product(db):
    '''A second receipt with the sack heavier: the product takes it.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    heavier = receipt('NI-000124')
    heavier.lines[0].product.presentations[0].weight_kg = 41
    wms_inbound.receive_inbound(db, CLIENT, heavier, 'NI-000124', VENDER)
    product = wms_inbound.list_products(db, CLIENT).items
    assert len(product) == 1 and product[0].presentations[0].weight_kg == 41


def test_a_receipt_that_cannot_be_placed_is_refused(db):
    '''No key, no facility in the city, an unknown presentation: nothing is recorded.'''
    with pytest.raises(InvalidInputError) as no_key:
        wms_inbound.receive_inbound(db, CLIENT, receipt(), ' ', VENDER)
    assert no_key.value.detail == InboundError.IDEMPOTENCY_KEY_REQUIRED.value
    with pytest.raises(RegisterNotFoundError) as no_city:
        wms_inbound.receive_inbound(db, CLIENT, receipt(), 'K-1', VENDER)
    assert no_city.value.detail == InboundError.CITY_NOT_FOUND.value
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    with pytest.raises(InvalidInputError) as unknown:
        wms_inbound.receive_inbound(db, CLIENT, receipt(unit = 'CAJA'), 'K-2', VENDER)
    assert unknown.value.detail == InboundError.UNKNOWN_UNIT.value
    assert not wms_inbound_records.list_inbound(db, CLIENT, None).items


def test_real_inventory_is_accepted_without_what_it_lacks(db):
    '''No lot, no expiry, the base named wrong: accepted; the base is the sack of factor 1.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    message = receipt(lot = None, expiry_date = None)
    message.lines[0].product.base_unit = 'PALET'
    accepted = wms_inbound.receive_inbound(db, CLIENT, message, 'NI-000300', VENDER)
    status = wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id))
    assert [(one.lot, one.quantity) for one in status.lines] == [(None, 320)]
    assert wms_inbound.list_products(db, CLIENT).items[0].base_unit == 'SACO'
