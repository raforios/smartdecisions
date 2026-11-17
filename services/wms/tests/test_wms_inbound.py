'''
    The catalog of products and the receipts from VENDER.

    What they protect: the catalog creates, corrects and withdraws products,
    setting aside what it cannot take; a receipt is accepted for a city
    where the client has a facility, with the lines whose product is in the
    catalog, and the rest set aside with their reason; a resend under the
    same key records nothing, and another message under it is refused;
    VENDER reads the status, never where it went.
'''
from datetime import date

import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms_inbound import (
    CATALOG_COLUMNS,
    CatalogFileIn,
    CatalogIn,
    InboundError,
    InboundIn,
    InboundKind,
    InboundStatus
)
from services import wms, wms_catalog, wms_inbound, wms_inbound_records
from tests.layout_fixtures import (  # pylint: disable=unused-import
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in
)

VENDER = 'vender@proani.com.bo'
CATALOG_HEADERS = {column.field: column.header for column in CATALOG_COLUMNS}
SACK = {'unit': 'SACO', 'factor': 1, 'length_cm': 80, 'width_cm': 50, 'height_cm': 15,
        'weight_kg': 40.2}
PALLET = {'unit': 'PALET', 'factor': 40, 'length_cm': 120, 'width_cm': 100, 'height_cm': 165,
          'weight_kg': 1630}


def catalog(*items: dict) -> CatalogIn:
    '''The catalog as DETESIM writes it: its date in their compact form.'''
    return CatalogIn.model_validate({'document_date': '20261112', 'items': list(items) or [
        {'sku': 'NUT-GALL-40', 'description': 'Alimento balanceado gallinas ponedoras 40 kg',
         'category': 'Avícola', 'brand': 'PROANI', 'tracks_lot': True, 'tracks_expiry': True,
         'presentations': [SACK, PALLET]},
        {'sku': 'SAL-MIN-25', 'description': 'Sal mineralizada 25 kg', 'tracks_lot': False,
         'tracks_expiry': False, 'presentations': [SACK]}]})


def load_catalog(db) -> None:
    '''Chicken feed, tracked by lot and expiry, and mineral salt, tracked by neither.'''
    wms_catalog.receive_catalog(db, CLIENT, catalog(), VENDER)


def receipt(
    reference: str = 'NI-000123',
    quantity: float = 320,
    **changes
) -> InboundIn:
    '''A receipt of chicken feed in sacks, as the contract's example.'''
    line = {'sku': 'NUT-GALL-40', 'unit': 'SACO', 'quantity': quantity, 'lot': 'L-2611-07',
            'expiry_date': '2027-05-07'}
    line.update(changes)
    return InboundIn.model_validate({'kind': InboundKind.RECEIPT, 'city': ' cochabamba ',
                                     'reference': reference, 'document_date': date(2026, 11, 12),
                                     'supplier': {'code': 'P-0045', 'name': 'Molinos del Valle'},
                                     'lines': [line]})


def test_a_receipt_waits_in_its_city_with_its_product(db):
    '''Accepted for Cochabamba, the product and its two presentations on record.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    load_catalog(db)
    accepted = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)

    assert (accepted.status, accepted.lines_received, accepted.lines_rejected) == (
        InboundStatus.RECEIVED, 1, [])
    listed = wms_inbound_records.list_inbound(db, CLIENT, 'Cochabamba').items
    assert [(one.reference, one.supplier_name) for one in listed] == [
        ('NI-000123', 'Molinos del Valle')]
    product = wms_inbound.list_products(db, CLIENT).items[0]
    assert (product.sku, product.base_unit, product.active) == ('NUT-GALL-40', 'SACO', True)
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
    load_catalog(db)
    first = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    again = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    assert again.request_id == first.request_id
    assert len(wms_inbound_records.list_inbound(db, CLIENT, None).items) == 1
    with pytest.raises(RegisterAlreadyExistsError) as other:
        wms_inbound.receive_inbound(db, CLIENT, receipt(quantity = 10), 'NI-000123', VENDER)
    assert other.value.detail == InboundError.DUPLICATE_REQUEST.value


def test_the_catalog_creates_corrects_and_withdraws(db):
    '''Two new; then the sack heavier and the salt withdrawn; what it cannot take is set aside.'''
    first = wms_catalog.receive_catalog(db, CLIENT, catalog(), VENDER)
    assert (first.created, first.updated, first.withdrawn, first.rejected) == (2, 0, 0, [])
    heavier = {**catalog().items[0].model_dump(), 'presentations': [{**SACK, 'weight_kg': 41}]}
    changes = wms_catalog.receive_catalog(db, CLIENT, catalog(
        heavier, {'sku': 'SAL-MIN-25', 'active': False}, {'sku': 'NUT-GALL-40', 'active': False},
        {'sku': 'NO-EXISTE', 'active': False}, {'sku': 'SIN-DATOS'}), VENDER)

    assert (changes.created, changes.updated, changes.withdrawn) == (0, 1, 1)
    assert [(one.line_number, one.reason) for one in changes.rejected] == [
        (3, InboundError.SKU_REPEATED), (4, InboundError.PRODUCT_NOT_FOUND),
        (5, InboundError.PRODUCT_DATA_REQUIRED)]
    products = {one.sku: one for one in wms_inbound.list_products(db, CLIENT).items}
    assert products['NUT-GALL-40'].presentations[0].weight_kg == 41
    assert len(products['NUT-GALL-40'].presentations) == 2 and not products['SAL-MIN-25'].active


def test_a_receipt_that_cannot_be_placed_is_refused(db):
    '''No key, no facility in the city: refused; no line that can enter: nothing recorded.'''
    with pytest.raises(InvalidInputError) as no_key:
        wms_inbound.receive_inbound(db, CLIENT, receipt(), ' ', VENDER)
    assert no_key.value.detail == InboundError.IDEMPOTENCY_KEY_REQUIRED.value
    with pytest.raises(RegisterNotFoundError) as no_city:
        wms_inbound.receive_inbound(db, CLIENT, receipt(), 'K-1', VENDER)
    assert no_city.value.detail == InboundError.CITY_NOT_FOUND.value
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    load_catalog(db)
    unknown = wms_inbound.receive_inbound(db, CLIENT, receipt(unit = 'CAJA'), 'K-2', VENDER)
    assert (unknown.request_id, unknown.status, unknown.lines_rejected[0].reason) == (
        None, InboundStatus.REJECTED, InboundError.UNKNOWN_UNIT)
    assert not wms_inbound_records.list_inbound(db, CLIENT, None).items


def test_only_the_lines_with_errors_are_set_aside(db):
    '''Out of the catalog, withdrawn, without lot or a new lot without expiry: set aside.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    load_catalog(db)
    wms_inbound.receive_inbound(db, CLIENT, receipt('NI-1', 10), 'NI-1', VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog({'sku': 'SAL-MIN-25', 'active': False}),
                                VENDER)
    good = receipt('NI-2', 5, expiry_date = '')
    message = InboundIn.model_validate({**good.model_dump(), 'lines': [
        good.lines[0].model_dump(), {'sku': 'NO-EXISTE', 'unit': 'SACO', 'quantity': 1},
        {'sku': 'SAL-MIN-25', 'unit': 'SACO', 'quantity': 1},
        {'sku': 'NUT-GALL-40', 'unit': 'SACO', 'quantity': 1},
        {'sku': 'NUT-GALL-40', 'unit': 'SACO', 'quantity': 1, 'lot': 'L-NUEVO'}]})
    accepted = wms_inbound.receive_inbound(db, CLIENT, message, 'NI-2', VENDER)

    assert (accepted.status, accepted.lines_received) == (InboundStatus.RECEIVED, 1)
    assert [(one.line_number, one.reason) for one in accepted.lines_rejected] == [
        (2, InboundError.PRODUCT_NOT_IN_CATALOG), (3, InboundError.PRODUCT_NOT_IN_CATALOG),
        (4, InboundError.LOT_REQUIRED), (5, InboundError.EXPIRY_REQUIRED)]
    again = wms_inbound.receive_inbound(db, CLIENT, message, 'NI-2', VENDER)
    assert again.request_id == accepted.request_id and len(again.lines_rejected) == 4


def _row(**cells) -> dict:
    '''A row of the template as FILES reads it: an empty cell comes as NaN.'''
    row = {column.header: float('nan') for column in CATALOG_COLUMNS}
    row.update({CATALOG_HEADERS[field]: value for field, value in cells.items()})
    return row


def test_the_template_is_read_by_code_with_a_presentation_per_row(
    db,
    monkeypatch
):
    '''Two rows make one product; a withdrawal, a bad cell and a row without code are reported.'''
    removed = []
    rows = [
        _row(sku = 'NUT-GALL-40', description = 'Gallinas 40 kg', tracks_lot = 'Sí',
             tracks_expiry = 'sí', unit = 'SACO', factor = 1, barcode = 7771234500012.0,
             length_cm = 80, width_cm = 50, height_cm = 15, weight_kg = 40.2),
        _row(sku = 'NUT-GALL-40', unit = 'PALET', factor = 40, length_cm = 120, width_cm = 100,
             height_cm = 165, weight_kg = 1630),
        _row(),
        _row(sku = 'OMO01', active = 'No'),
        _row(sku = 4512, description = 'Malo', tracks_lot = 'Quizá', tracks_expiry = 'No',
             unit = 'CAJA', factor = 1, length_cm = 1, width_cm = 1, height_cm = 1, weight_kg = 1),
        _row(description = 'Sin código')]
    monkeypatch.setattr(wms_catalog, 'read_file_rows', lambda key, token: rows)
    monkeypatch.setattr(wms_catalog, 'delete_stored_file', lambda key, token: removed.append(key))
    taken = wms_catalog.receive_catalog_file(
        db, CLIENT, CatalogFileIn(file_key = 'catalogo.xlsx', document_date = '20261117'),
        VENDER, 'Bearer x')

    assert (taken.created, removed) == (1, ['catalogo.xlsx'])
    assert [(one.line_number, one.sku, one.reason) for one in taken.rejected] == [
        (5, 'OMO01', InboundError.PRODUCT_NOT_FOUND),
        (6, '4512', InboundError.PRODUCT_DATA_INVALID),
        (7, '', InboundError.PRODUCT_DATA_REQUIRED)]
    product = wms_inbound.list_products(db, CLIENT).items[0]
    assert [(one.unit, one.barcode) for one in product.presentations] == [
        ('SACO', '7771234500012'), ('PALET', None)]
    monkeypatch.setattr(wms_catalog, 'read_file_rows', lambda key, token: [_row()])
    with pytest.raises(InvalidInputError) as empty:
        wms_catalog.receive_catalog_file(
            db, CLIENT, CatalogFileIn(file_key = 'vacio.xlsx', document_date = '2026-11-17'),
            VENDER, 'Bearer x')
    assert empty.value.detail == InboundError.EMPTY_FILE.value
