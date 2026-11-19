'''
    What VENDER describes and the receipts it sends.

    What they protect: suppliers, VENDER's warehouses and products are found
    by VENDER's id, so a code changed in VENDER reaches the same row, and a
    code another id holds is refused; the catalog always comes whole and
    withdraws what it no longer has; a receipt goes into the warehouse
    matched to VENDER's code, of a supplier it knows, with the lines that can
    enter and the rest set aside with their reason; a resend under the same
    key records nothing, and another message under it is refused; VENDER
    reads the status, never where it went.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms import VenderMatchIn, WarehouseStatus, WarehouseStatusIn, WmsError
from schemas.wms_inbound import (
    CATALOG_COLUMNS,
    CatalogFileIn,
    CatalogIn,
    InboundError,
    InboundIn,
    InboundStatus,
    SuppliersIn,
    VenderWarehousesIn
)
from services import wms, wms_catalog, wms_inbound, wms_inbound_records, wms_vender
from services import wms_status, wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    A2,
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in,
    warehouse_in
)

VENDER = 'vender@proani.com.bo'
CATALOG_HEADERS = {column.field: column.header for column in CATALOG_COLUMNS}
# The chicken feed: a sack is the unit and a pallet of 40 the package.
GALL = {'Id': 1, 'sku': 'NUT-GALL-40', 'supplier': 'UNI01', 'factor': 40,
        'barcode': '7771234500012', 'length_cm_uni': 80, 'width_cm_uni': 50,
        'height_cm_uni': 15, 'weight_kg_uni': 40.2, 'length_cm_pack': 120,
        'width_cm_pack': 100, 'height_cm_pack': 165, 'weight_kg_pack': 1630}
# The salt, sold by the unit: VENDER writes its measures without `_uni`.
SALT = {'Id': 2, 'sku': 'SAL-MIN-25', 'supplier': 'UNI01', 'factor': 1, 'length_cm': 60,
        'width_cm': 40, 'height_cm': 12, 'weight_kg': 25.1, 'length_cm_pack': 60,
        'width_cm_pack': 40, 'height_cm_pack': 12, 'weight_kg_pack': 25.1}
# How VENDER names the fields of a line that we name otherwise.
VENDER_NAMES = {'lot': 'lote', 'expiry_date': 'expiration'}
# Another supplier's product.
OMO = {**SALT, 'Id': 3, 'sku': 'OMO01', 'supplier': 'NES01'}


def suppliers(*items: dict) -> SuppliersIn:
    '''VENDER's suppliers, the kind as VENDER writes it.'''
    return SuppliersIn.model_validate({'kind': 'SUPLIER', 'items': list(items) or [
        {'Id': 1, 'code': 'UNI01', 'name': 'Unilever'},
        {'Id': 2, 'code': 'NES01', 'name': 'Nestle'}]})


def vender_warehouses(*items: dict) -> VenderWarehousesIn:
    '''VENDER's central warehouse, for sale, and the damaged one, not.'''
    return VenderWarehousesIn.model_validate({'kind': 'WAREHOUSE', 'items': list(items) or [
        {'Id': 1, 'code': '1', 'description': 'Almacen Central', 'lat': '0', 'lon': '0',
         'sale': True},
        {'Id': 2, 'code': '2', 'description': 'Almacen Danados', 'lat': '-17.39',
         'lon': '-66.16', 'sale': False}]})


def catalog(*items: dict) -> CatalogIn:
    '''The whole catalog: the feed, the salt and another supplier's product.'''
    return CatalogIn.model_validate({'kind': 'CATALOG', 'items': list(items) or [GALL, SALT, OMO]})


def load_catalog(db) -> None:
    '''VENDER's suppliers, warehouses and catalog.'''
    wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER)
    wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(), VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog(), VENDER)


def vender_warehouse_id(
    db,
    code: str = '1'
) -> int:
    '''The id of VENDER's warehouse of that code.'''
    return next(one.vender_warehouse_id for one in
                wms_vender.list_vender_warehouses(db, CLIENT).items if one.code == code)


def matched_warehouse(
    db,
    facility_id: int,
    code: str = '1'
) -> int:
    '''A1, matched to VENDER's warehouse of that code.'''
    warehouse_id = wms_warehouses.create_warehouse(db, CLIENT, facility_id, warehouse_in(A1),
                                                   MANAGER).warehouse_id
    wms_warehouses.match_vender_warehouse(db, CLIENT, (warehouse_id, VenderMatchIn(
        vender_warehouse_id = vender_warehouse_id(db, code))), MANAGER)
    return warehouse_id


def receipt(
    reference: str = 'NI-000123',
    quantity: float = 320,
    **changes
) -> InboundIn:
    '''A receipt of chicken feed in sacks into VENDER's warehouse 1; the reference as its note.'''
    line = {'sku': 'NUT-GALL-40', 'units': quantity, 'lote': 'L-2611-07',
            'expiration': '20270507'}
    # Our names stand for VENDER's: the tests write `lot`, VENDER `lote`.
    line.update({VENDER_NAMES.get(field, field): value for field, value in changes.items()})
    return InboundIn.model_validate({'kind': 'INGRESO', 'document_date': '20261112',
                                     'supplier': 'UNI01', 'warhouseCode': '1',
                                     'description': reference, 'items': [line]})


def _ready(db) -> int:
    '''The facility, VENDER's data and A1 matched to warehouse 1.'''
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    load_catalog(db)
    return matched_warehouse(db, facility_id)


def test_a_receipt_waits_in_its_warehouse_in_units(db):
    '''Two pallets and five sacks are 85 sacks, in A1; the product with its supplier.'''
    warehouse_id = _ready(db)
    accepted = wms_inbound.receive_inbound(
        db, CLIENT, receipt(units = 5, packages = 2), 'NI-000123', VENDER)

    assert (accepted.status, accepted.lines_received, accepted.lines_rejected) == (
        InboundStatus.RECEIVED, 1, [])
    listed = wms_inbound_records.list_inbound(db, CLIENT, warehouse_id).items
    assert [(one.warehouse_code, one.supplier_name, one.description) for one in listed] == [
        ('A1', 'Unilever', 'NI-000123')]
    product = wms_inbound.list_products(db, CLIENT).items[0]
    assert (product.sku, product.supplier_name, product.factor, product.active) == (
        'NUT-GALL-40', 'Unilever', 40, True)
    status = wms_inbound.inbound_status(db, CLIENT, int(accepted.request_id))
    assert (status.supplier, status.warehouse_code) == ('UNI01', '1')
    assert [(one.lot, one.units, one.packages, one.quantity, one.quantity_done)
            for one in status.lines] == [('L-2611-07', 5, 2, 85, 0)]
    with pytest.raises(RegisterNotFoundError) as foreign:
        wms_inbound.inbound_status(db, OTHER_CLIENT, int(accepted.request_id))
    assert foreign.value.detail == InboundError.REQUEST_NOT_FOUND.value


def test_a_resend_records_nothing_and_another_message_is_refused(db):
    '''Same key and body: same answer; other body: DUPLICATE_REQUEST; no key: recorded again.'''
    _ready(db)
    first = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    again = wms_inbound.receive_inbound(db, CLIENT, receipt(), 'NI-000123', VENDER)
    assert again.request_id == first.request_id
    with pytest.raises(RegisterAlreadyExistsError) as other:
        wms_inbound.receive_inbound(db, CLIENT, receipt(quantity = 10), 'NI-000123', VENDER)
    assert other.value.detail == InboundError.DUPLICATE_REQUEST.value
    wms_inbound.receive_inbound(db, CLIENT, receipt(), None, VENDER)
    assert len(wms_inbound_records.list_inbound(db, CLIENT, None).items) == 2


def test_the_catalog_is_whole_and_found_by_vender_id(db):
    '''A SKU changed reaches the same product; the absent is withdrawn, the refused stays.'''
    wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER)
    first = wms_catalog.receive_catalog(db, CLIENT, catalog(), VENDER)
    assert (first.created, first.updated, first.withdrawn, first.rejected) == (3, 0, 0, [])
    renamed = {**GALL, 'sku': 'NUT-GALL-40B', 'weight_kg_uni': 41, 'stockMinUni': 100,
               'stockMaxUni': 10000}
    changes = wms_catalog.receive_catalog(db, CLIENT, catalog(
        renamed, {**renamed, 'Id': 9}, {**SALT, 'Id': 1}, {**OMO, 'sku': 'SAL-MIN-25'},
        {**OMO, 'Id': 7, 'sku': 'NUEVO', 'supplier': 'XX'},
        {**OMO, 'Id': 8, 'sku': 'AL-REVES', 'stockMinUni': 50, 'stockMaxUni': 10}), VENDER)

    assert (changes.created, changes.updated, changes.withdrawn) == (0, 1, 1)
    assert [(one.line_number, one.reason) for one in changes.rejected] == [
        (2, InboundError.CODE_REPEATED), (3, InboundError.ID_REPEATED),
        (4, InboundError.CODE_TAKEN), (5, InboundError.SUPPLIER_NOT_FOUND),
        (6, InboundError.STOCK_RANGE_INVALID)]
    products = {one.vender_id: one for one in wms_inbound.list_products(db, CLIENT).items}
    assert (products[1].sku, products[1].weight_kg_uni) == ('NUT-GALL-40B', 41)
    assert (products[1].stock_min_uni, products[1].stock_max_uni) == (100, 10000)
    assert (products[2].active, products[3].active) == (False, True)
    back = wms_catalog.receive_catalog(db, CLIENT, catalog(GALL, SALT, OMO), VENDER)
    assert (back.updated, back.withdrawn) == (3, 0)
    assert all(one.active for one in wms_inbound.list_products(db, CLIENT).items)


def test_a_product_keeps_its_name_when_the_catalog_does_not_bring_it(db):
    '''Named once; the catalog again without names: the name stays; a new one replaces it.'''
    wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog({**GALL, 'name': ' Alimento pollos '}, SALT),
                                VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog(GALL, SALT), VENDER)
    names = {one.sku: one.name for one in wms_inbound.list_products(db, CLIENT).items}
    assert names == {'NUT-GALL-40': 'Alimento pollos', 'SAL-MIN-25': None}
    wms_catalog.receive_catalog(db, CLIENT, catalog({**GALL, 'name': 'Balanceado'}), VENDER)
    assert wms_inbound.list_products(db, CLIENT).items[0].name == 'Balanceado'


def test_suppliers_and_vender_warehouses_keep_their_vender_id(db):
    '''A code changed by id; a code another id holds is refused; 0 is no point.'''
    wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER)
    changed = wms_vender.receive_suppliers(db, CLIENT, suppliers(
        {'Id': 1, 'code': 'UNI02', 'name': 'Unilever Bolivia'},
        {'Id': 3, 'code': 'NES01', 'name': 'Otro'}), VENDER)
    assert (changed.created, changed.updated) == (0, 1)
    assert [(one.code, one.reason) for one in changed.rejected] == [
        ('NES01', InboundError.CODE_TAKEN)]
    assert [(one.vender_id, one.code, one.name) for one in
            wms_vender.list_suppliers(db, CLIENT).items] == [
        (2, 'NES01', 'Nestle'), (1, 'UNI02', 'Unilever Bolivia')]
    taken = wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(), VENDER)
    assert (taken.created, taken.rejected) == (2, [])
    listed = wms_vender.list_vender_warehouses(db, CLIENT).items
    assert [(one.code, one.lat, one.lng, one.sale) for one in listed] == [
        ('1', None, None, True), ('2', -17.39, -66.16, False)]


def test_a_warehouse_of_the_layout_is_one_of_vender(db):
    '''Matched once, and only then in use; a second, another client's, an unknown: refused.'''
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    wms_vender.receive_vender_warehouses(db, CLIENT, vender_warehouses(), VENDER)
    warehouse_id = matched_warehouse(db, facility_id)
    assert wms_warehouses.warehouse_out(
        wms.find_warehouse(db, CLIENT, warehouse_id)).vender_code == '1'
    listed = wms_vender.list_vender_warehouses(db, CLIENT).items
    assert [(one.code, one.warehouse_code) for one in listed] == [('1', 'A1'), ('2', None)]
    second = wms_warehouses.create_warehouse(db, CLIENT, facility_id,
                                             warehouse_in(A2, code = 'A2'), MANAGER).warehouse_id
    with pytest.raises(InvalidInputError) as unmatched:
        wms_status.set_status(db, CLIENT, second,
                              WarehouseStatusIn(status = WarehouseStatus.IN_USE), MANAGER)
    assert unmatched.value.detail == WmsError.VENDER_WAREHOUSE_REQUIRED.value
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        wms_warehouses.match_vender_warehouse(db, CLIENT, (second, VenderMatchIn(
            vender_warehouse_id = vender_warehouse_id(db))), MANAGER)
    assert taken.value.detail == WmsError.VENDER_WAREHOUSE_TAKEN.value
    undone = wms_warehouses.match_vender_warehouse(db, CLIENT, (warehouse_id, VenderMatchIn()),
                                                   MANAGER)
    assert (undone.vender_code, undone.vender_id) == (None, None)
    with pytest.raises(RegisterNotFoundError) as unknown:
        wms_vender.check_vender_warehouse(db, OTHER_CLIENT, vender_warehouse_id(db), None)
    assert unknown.value.detail == WmsError.VENDER_WAREHOUSE_NOT_FOUND.value


def test_a_receipt_that_cannot_be_placed_is_refused(db):
    '''A code no warehouse is matched to, an unknown supplier, no line that can enter.'''
    facility_id = wms.create_facility(db, CLIENT, facility_in(), MANAGER).facility_id
    load_catalog(db)
    with pytest.raises(RegisterNotFoundError) as unmatched:
        wms_inbound.receive_inbound(db, CLIENT, receipt(), 'K-1', VENDER)
    assert unmatched.value.detail == InboundError.WAREHOUSE_NOT_MATCHED.value
    matched_warehouse(db, facility_id)
    stranger = InboundIn.model_validate({**receipt().model_dump(), 'supplier': 'XX'})
    with pytest.raises(RegisterNotFoundError) as no_supplier:
        wms_inbound.receive_inbound(db, CLIENT, stranger, 'K-2', VENDER)
    assert no_supplier.value.detail == InboundError.SUPPLIER_NOT_FOUND.value
    empty = wms_inbound.receive_inbound(db, CLIENT, receipt(units = 0), 'K-3', VENDER)
    assert (empty.request_id, empty.status, empty.lines_rejected[0].reason) == (
        None, InboundStatus.REJECTED, InboundError.QUANTITY_REQUIRED)
    assert not wms_inbound_records.list_inbound(db, CLIENT, None).items


def test_only_the_lines_with_errors_are_set_aside(db):
    '''Out of the catalog, withdrawn, another supplier's, or an expiry not its lot's.'''
    _ready(db)
    wms_inbound.receive_inbound(db, CLIENT, receipt('NI-1', 10), 'NI-1', VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog(GALL, OMO), VENDER)
    good = receipt('NI-2', 5).model_dump(by_alias = False)
    message = InboundIn.model_validate({**good, 'items': [
        good['items'][0], {'sku': 'NO-EXISTE', 'units': 1}, {'sku': 'SAL-MIN-25', 'units': 1},
        {'sku': 'OMO01', 'units': 1},
        {'sku': 'NUT-GALL-40', 'units': 1, 'lote': 'L-2611-07', 'expiration': '20280101'}]})
    accepted = wms_inbound.receive_inbound(db, CLIENT, message, 'NI-2', VENDER)

    assert (accepted.status, accepted.lines_received) == (InboundStatus.RECEIVED, 1)
    assert [(one.line_number, one.reason) for one in accepted.lines_rejected] == [
        (2, InboundError.PRODUCT_NOT_IN_CATALOG), (3, InboundError.PRODUCT_NOT_IN_CATALOG),
        (4, InboundError.OTHER_SUPPLIER), (5, InboundError.EXPIRY_MISMATCH)]
    again = wms_inbound.receive_inbound(db, CLIENT, message, 'NI-2', VENDER)
    assert again.request_id == accepted.request_id and len(again.lines_rejected) == 4


def _row(**cells) -> dict:
    '''A row of the template as FILES reads it: an empty cell comes as NaN.'''
    row = {column.header: float('nan') for column in CATALOG_COLUMNS}
    row.update({CATALOG_HEADERS[field]: value for field, value in cells.items()})
    return row


def test_the_template_is_read_one_product_per_row(
    db,
    monkeypatch
):
    '''A product per row; a bad row is reported and its product stays; an empty file is refused.'''
    wms_vender.receive_suppliers(db, CLIENT, suppliers(), VENDER)
    wms_catalog.receive_catalog(db, CLIENT, catalog(), VENDER)
    removed = []
    measures = {field: value for field, value in GALL.items() if field.endswith(('_uni', '_pack'))}
    rows = [_row(vender_id = 1, sku = 'NUT-GALL-40', supplier = 'UNI01', factor = 40,
                 barcode = 7771234500012, **measures),
            _row(),
            _row(vender_id = 2.0, sku = 'SAL-MIN-25', supplier = 'UNI01', factor = 'muchos')]
    monkeypatch.setattr(wms_catalog, 'read_file_rows', lambda key, token: rows)
    monkeypatch.setattr(wms_catalog, 'delete_stored_file', lambda key, token: removed.append(key))
    taken = wms_catalog.receive_catalog_file(db, CLIENT, CatalogFileIn(file_key = 'catalogo.xlsx'),
                                             VENDER, 'Bearer x')

    assert (taken.updated, taken.withdrawn, removed) == (1, 1, ['catalogo.xlsx'])
    assert [(one.line_number, one.code, one.reason) for one in taken.rejected] == [
        (4, 'SAL-MIN-25', InboundError.PRODUCT_DATA_INVALID)]
    products = {one.sku: one for one in wms_inbound.list_products(db, CLIENT).items}
    assert products['NUT-GALL-40'].barcode == '7771234500012'
    assert (products['SAL-MIN-25'].active, products['OMO01'].active) == (True, False)
    monkeypatch.setattr(wms_catalog, 'read_file_rows', lambda key, token: [_row()])
    with pytest.raises(InvalidInputError) as empty:
        wms_catalog.receive_catalog_file(db, CLIENT, CatalogFileIn(file_key = 'vacio.xlsx'),
                                         VENDER, 'Bearer x')
    assert empty.value.detail == InboundError.EMPTY_FILE.value
