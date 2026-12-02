'''
    Every endpoint of the layout: each returns its model assembled, and
    every change is audited.

    `request` is None, so no usage log leaves; the audit hook is replaced by a
    recorder.
'''
import asyncio
from unittest.mock import patch

import pytest

from core import utils
from core.db_connection import ENGINE
from controllers import wms as controllers
from controllers import wms_direct as direct_controllers
from controllers import wms_inbound as inbound_controllers
from controllers import wms_layout as layout_controllers
from controllers import wms_members as members_controllers
from controllers import wms_outbound as outbound_controllers
from controllers import wms_report as report_controllers
from controllers import wms_replacements as replacement_controllers
from controllers import wms_stock as stock_controllers
from schemas.wms import (
    CallerOut,
    FacilitiesResponse,
    FacilityOut,
    FacilityRole,
    LayoutVersionsResponse,
    MemberIn,
    MemberOut,
    MembersResponse,
    WarehouseOut,
    WarehousesResponse,
    WarehouseStatus,
    WarehouseStatusIn,
    VenderMatchIn
)
from schemas.wms_inbound import (
    CatalogAccepted,
    CatalogFileIn,
    DocumentBody,
    InboundAccepted,
    InboundIn,
    InboundListResponse,
    InboundStatus,
    InboundStatusOut,
    MastersAccepted,
    ProductsResponse,
    SuppliersResponse,
    VenderWarehousesResponse
)
from schemas.wms import TenantIn, TenantOut, TenantsResponse
from schemas.wms_direct import ConfirmIn, ConfirmOut, DirectKind, PendingResponse
from schemas.wms_codes import CodeIn, CodeKind, CodePresentation, CodesResponse, ReadOut
from schemas.wms_initial_load import FoundIn, FoundItem, FoundOut, InitialLoadOut
from schemas.wms_integration import MessagesResponse
from schemas.wms_layout import (
    AisleIn,
    CodingIn,
    CodingOut,
    ElementTypeChangeIn,
    ElementTypeIn,
    ElementTypeOut,
    ElementTypesResponse,
    LabelFormat,
    LabelsIn,
    LabelsOut,
    LayoutDraftIn,
    LayoutIn,
    LayoutOut,
    WarehouseLayoutVersionsResponse
)
from schemas.wms_outbound import INVENTORY_BREAK, OutboundAccepted, OutboundListResponse
from schemas.wms_outbound import OutboundBody, OutboundStatusOut
from schemas.wms_indicators import Indicators
from schemas.wms_report import MovementsReport, ReportQuery
from schemas.wms_replacements import ReplacementOut, ReplacementQuery, ReplacementsResponse
from schemas.wms_stock import MoveIn, MovementsResponse
from schemas.wms_stock import MovesDone, SuggestionsResponse, SwapIn, VehicleIn, VehicleOut
from schemas.wms_stock import VehiclesResponse
from schemas.wms_stock import ExpiryRanges, StockLevelsOut, WarehouseStockOut
from services import wms, wms_catalog, wms_inbound, wms_labels, wms_members, wms_stock
from services import wms_tenants
from services import wms_placement
from tests.test_wms_inbound import (
    VENDER,
    catalog,
    matched_warehouse,
    receipt,
    vender_warehouse_id,
    suppliers,
    vender_warehouses
)
from tests.test_wms_outbound import _stock, order
from tests.test_wms_placement import _warehouse
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    A2,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
    put_in_use,
    warehouse_in
)


@pytest.fixture(name = 'audited')
def _audited():
    '''
        Records every audit the controllers send, without reaching EVENTS.

        Returns:
            list: (entity, action) pairs, in order.
    '''
    calls: list = []

    def _record(
        result, # pylint: disable=unused-argument
        kwargs, # pylint: disable=unused-argument
        spec
    ):
        calls.append((spec.entity_name, spec.action))
        return {}

    async def _no_send(
        audit_data, # pylint: disable=unused-argument
        authorization # pylint: disable=unused-argument
    ):
        return None

    with patch.object(utils, '_audit_payload', _record), \
            patch.object(utils, 'send_audit_event', _no_send):
        yield calls


def test_the_layout_endpoints_return_their_models(
    db,
    audited
):
    '''Facility, warehouses and history, end to end through the controllers.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    created = asyncio.run(controllers.create_facility_controller(
        facility = facility_in(), **common))
    facility_id = created.facility_id
    updated = asyncio.run(controllers.update_facility_controller(
        target = (facility_id, facility_in()), **common))
    listed = asyncio.run(controllers.list_facilities_controller(**common))
    one = asyncio.run(controllers.get_facility_controller(facility_id = facility_id, **common))
    first = asyncio.run(controllers.create_warehouse_controller(
        target = (facility_id, warehouse_in(A1)), **common))
    changed = asyncio.run(controllers.update_warehouse_controller(
        target = (first.warehouse_id, warehouse_in(A1, 'Saldos')), **common))
    asyncio.run(controllers.create_warehouse_controller(
        target = (facility_id, warehouse_in(A2, code = 'A2')), **common))
    removed = asyncio.run(controllers.remove_warehouse_controller(
        warehouse_id = first.warehouse_id, **common))
    warehouses = asyncio.run(controllers.list_warehouses_controller(
        facility_id = facility_id, **common))
    versions = asyncio.run(controllers.list_layout_versions_controller(
        facility_id = facility_id, **common))

    assert isinstance(created, FacilityOut) and isinstance(updated, FacilityOut)
    assert isinstance(listed, FacilitiesResponse) and isinstance(one, FacilityOut)
    assert isinstance(changed, WarehouseOut) and changed.name == 'Saldos'
    assert isinstance(removed, WarehouseOut)
    assert isinstance(warehouses, WarehousesResponse)
    assert [item.code for item in warehouses.items] == ['A2']
    # Nothing is in use: the plan has no history yet.
    assert isinstance(versions, LayoutVersionsResponse) and not versions.items
    assert audited == [('Facility', 'CREATE'), ('Facility', 'UPDATE'), ('Warehouse', 'CREATE'),
                       ('Warehouse', 'UPDATE'), ('Warehouse', 'CREATE'), ('Warehouse', 'DELETE')]


def test_the_inside_endpoints_return_their_models(
    db,
    audited
):
    '''Kinds of element, the layout and its versions, through the controllers.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    facility = asyncio.run(controllers.create_facility_controller(
        facility = facility_in(), **common))
    warehouse = asyncio.run(controllers.create_warehouse_controller(
        target = (facility.facility_id, warehouse_in(A1)), **common))
    types = asyncio.run(layout_controllers.list_element_types_controller(**common))
    added = asyncio.run(layout_controllers.create_element_type_controller(
        element_type = ElementTypeIn(code = 'MEZZANINE', name = 'Entrepiso', code_letter = 'M',
                                     has_levels = True, color = '#445566'), **common))
    proposed = asyncio.run(layout_controllers.preview_layout_controller(target = (
        warehouse.warehouse_id, LayoutDraftIn(
            element_type_id = types.items[0].element_type_id, element_width_m = 2.7,
            element_depth_m = 1.1, levels = 3, level_height_m = 1.5, aisle_width_m = 3,
            wall_margin_m = 1, staging_depth_m = 6)), **common))
    assert isinstance(proposed, LayoutIn) and proposed.aisles and proposed.elements
    saved = asyncio.run(layout_controllers.save_layout_controller(target = (
        warehouse.warehouse_id, LayoutIn(aisles = [AisleIn(
            key = 'a', number = 1, pos_x_m = 2, pos_y_m = 10, width_m = 40, length_m = 3,
            bay_m = 6)])), **common))
    coded = asyncio.run(layout_controllers.set_coding_controller(
        coding = CodingIn(aisle_prefix = 'C', level_prefix = 'NV', separator = '-'), **common))
    changed = asyncio.run(layout_controllers.change_element_type_controller(
        target = (added.element_type_id, ElementTypeChangeIn(
            name = 'Entrepiso', code_letter = 'Q', color = '#445566')), **common))
    read = asyncio.run(layout_controllers.get_layout_controller(
        warehouse_id = warehouse.warehouse_id, **common))
    asyncio.run(inbound_controllers.receive_vender_warehouses_controller(
        warehouses = vender_warehouses(), **common))
    matched = asyncio.run(controllers.match_vender_warehouse_controller(target = (
        warehouse.warehouse_id, VenderMatchIn(vender_warehouse_id = vender_warehouse_id(db))),
        **common))
    assert isinstance(matched, WarehouseOut) and matched.vender_code == '1'
    asyncio.run(controllers.set_warehouse_status_controller(
        target = (warehouse.warehouse_id, WarehouseStatusIn(status = WarehouseStatus.IN_USE)),
        **common))
    coding = asyncio.run(layout_controllers.get_coding_controller(**common))
    versions = asyncio.run(layout_controllers.list_warehouse_layout_versions_controller(
        warehouse_id = warehouse.warehouse_id, **common))

    assert isinstance(types, ElementTypesResponse) and isinstance(added, ElementTypeOut)
    assert isinstance(changed, ElementTypeOut) and changed.code_letter == 'Q'
    assert isinstance(coded, CodingOut) and isinstance(coding, CodingOut) and coding.locked
    assert isinstance(saved, LayoutOut) and isinstance(read, LayoutOut)
    assert [aisle.number for aisle in read.aisles] == [1]
    # Put in use: its layout as it stood is the first version.
    assert isinstance(versions, WarehouseLayoutVersionsResponse) and len(versions.items) == 1
    assert audited[-7:] == [('ElementType', 'CREATE'), ('WarehouseLayout', 'UPDATE'),
                            ('Coding', 'UPDATE'), ('ElementType', 'UPDATE'),
                            ('VenderWarehouse', 'UPDATE'), ('Warehouse', 'UPDATE'),
                            ('Warehouse', 'STATUS')]


def test_the_vender_endpoints_return_their_models(
    db,
    audited
):
    '''Suppliers, warehouses, the catalog, a receipt, its status, the lists and the products.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    facility_id = asyncio.run(controllers.create_facility_controller(
        facility = facility_in(), **common)).facility_id
    sent = asyncio.run(inbound_controllers.receive_suppliers_controller(
        suppliers = suppliers(), **common))
    assert isinstance(sent, MastersAccepted) and audited[-1] == ('Supplier', 'UPDATE')
    sent = asyncio.run(inbound_controllers.receive_vender_warehouses_controller(
        warehouses = vender_warehouses(), **common))
    assert isinstance(sent, MastersAccepted) and audited[-1] == ('VenderWarehouse', 'UPDATE')
    taken = asyncio.run(inbound_controllers.receive_catalog_controller(catalog = catalog(),
                                                                       **common))
    assert isinstance(taken, CatalogAccepted) and audited[-1] == ('Catalog', 'UPDATE')
    warehouse_id = matched_warehouse(db, facility_id)
    accepted = asyncio.run(inbound_controllers.receive_inbound_controller(
        inbound = receipt(), **common))
    status = asyncio.run(inbound_controllers.inbound_status_controller(
        request_id = int(accepted.request_id), **common))
    listed = asyncio.run(inbound_controllers.list_inbound_controller(
        warehouse_id = warehouse_id, **common))
    products = asyncio.run(inbound_controllers.list_products_controller(**common))
    known = asyncio.run(inbound_controllers.list_wms_suppliers_controller(**common))
    theirs = asyncio.run(inbound_controllers.list_vender_warehouses_controller(**common))
    received = asyncio.run(inbound_controllers.list_messages_controller(day = None, **common))

    assert isinstance(accepted, InboundAccepted) and isinstance(status, InboundStatusOut)
    assert isinstance(listed, InboundListResponse) and len(listed.items) == 1
    assert isinstance(products, ProductsResponse) and len(products.items) == 3
    assert isinstance(known, SuppliersResponse) and len(known.items) == 2
    assert isinstance(theirs, VenderWarehousesResponse) and theirs.items[0].warehouse_id
    assert isinstance(received, MessagesResponse) and len(received.items) == 4
    assert audited[-1] == ('InboundRequest', 'CREATE')


def test_the_catalog_file_endpoint_returns_its_model(
    db,
    audited,
    monkeypatch
):
    '''The catalog filled in the template; FILES is replaced by the rows it would give.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    asyncio.run(inbound_controllers.receive_suppliers_controller(suppliers = suppliers(),
                                                                 **common))
    row = {'Id VENDER': 2, 'SKU': 'SAL-MIN-25', 'Proveedor': 'UNI01', 'Factor': 1,
           'Largo unidad (cm)': 60, 'Ancho unidad (cm)': 40, 'Alto unidad (cm)': 12,
           'Peso unidad (kg)': 25.1, 'Largo paquete (cm)': 60, 'Ancho paquete (cm)': 40,
           'Alto paquete (cm)': 12, 'Peso paquete (kg)': 25.1}
    monkeypatch.setattr(wms_catalog, 'read_file_rows', lambda key, token: [row])
    monkeypatch.setattr(wms_catalog, 'delete_stored_file', lambda key, token: None)
    taken = asyncio.run(inbound_controllers.receive_catalog_file_controller(target = (
        CatalogFileIn(file_key = 'catalogo.xlsx'), 'Bearer x'), **common))

    assert isinstance(taken, CatalogAccepted) and taken.created == 1
    assert audited[-1] == ('Catalog', 'UPDATE')


def test_the_members_endpoints_return_their_models(
    db,
    audited
):
    '''Who is calling, a role given, the members, and one taken out.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    token = wms_members.CALLER.set(None)
    try:
        wms_members.load_caller(db, {'email': MANAGER, 'role': 'MANAGER', 'client': CLIENT})
        facility_id = asyncio.run(controllers.create_facility_controller(
            facility = facility_in(), **common)).facility_id
        caller = asyncio.run(members_controllers.caller_controller(**common))
        member = MemberIn(user_email = 'operador@proani.com.bo', role = FacilityRole.OPERATOR)
        saved = asyncio.run(members_controllers.save_member_controller(
            target = (facility_id, member), **common))
        listed = asyncio.run(members_controllers.list_members_controller(
            facility_id = facility_id, **common))
        left = asyncio.run(members_controllers.remove_member_controller(
            target = (facility_id, 'operador@proani.com.bo'), **common))
    finally:
        wms_members.CALLER.reset(token)

    assert isinstance(caller, CallerOut) and caller.sees_all and isinstance(saved, MemberOut)
    assert isinstance(listed, MembersResponse) and len(listed.items) == 1 and not left.items
    assert audited[-2:] == [('FacilityMember', 'UPDATE'), ('FacilityMember', 'DELETE')]


def test_the_stock_endpoints_return_their_models(
    db,
    audited
):
    '''A receipt placed by itself, and the warehouse's stock and levels.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    warehouse_id, _ = _warehouse(db)
    accepted = asyncio.run(inbound_controllers.receive_inbound_controller(
        inbound = receipt('NI-000123', 10), **common))
    stock = asyncio.run(stock_controllers.warehouse_stock_controller(
        warehouse_id = warehouse_id, **common))
    levels = asyncio.run(stock_controllers.stock_levels_controller(
        warehouse_id = warehouse_id, **common))
    saved = asyncio.run(stock_controllers.save_expiry_ranges_controller(
        ranges = ExpiryRanges(green_days = 60, red_days = 20), **common))
    ranges = asyncio.run(stock_controllers.expiry_ranges_controller(**common))

    assert accepted.status is InboundStatus.COMPLETED
    assert isinstance(stock, WarehouseStockOut) and len(stock.locations) == 1
    assert isinstance(levels, StockLevelsOut) and levels.for_sale
    assert isinstance(ranges, ExpiryRanges) and ranges == saved
    assert audited[-2:] == [('InboundRequest', 'CREATE'), ('ExpiryRanges', 'UPDATE')]


def test_the_initial_load_endpoints_return_their_models(
    db,
    audited
):
    '''What the walk found, and the progress of the initial load.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    warehouse_id, _ = _warehouse(db)
    asyncio.run(inbound_controllers.receive_inbound_controller(inbound = InboundIn.model_validate(
        {**receipt('CI-1', 10).model_dump(), 'initial_load': True}), **common))
    warehouse = wms.find_warehouse(db, CLIENT, warehouse_id)
    spot = wms_stock.spots_of(db, CLIENT, [warehouse])[0]
    found = asyncio.run(stock_controllers.register_found_controller(found = FoundIn(
        label_id = spot.level.label_id, sku = 'NUT-GALL-40', lot = 'L-2611-07', units = 4),
        **common))
    progress = asyncio.run(stock_controllers.initial_load_controller(
        warehouse_id = warehouse_id, **common))
    assert audited[-1] == ('Movement', 'FOUND')
    back = asyncio.run(stock_controllers.take_back_found_controller(item = FoundItem(
        label_id = spot.level.label_id, sku = 'NUT-GALL-40', lot = 'L-2611-07', units = 1),
        **common))

    assert isinstance(found, FoundOut) and found.to_place == 6
    assert isinstance(progress, InitialLoadOut) and progress.found == 4
    assert isinstance(back, FoundOut) and back.to_place == 7
    assert audited[-1] == ('Movement', 'ADJUST')


def test_the_code_endpoints_return_their_models(
    db,
    audited
):
    '''A code given, listed, read and taken off.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    _warehouse(db)
    product_id = wms_inbound.list_products(db, CLIENT).items[0].product_id
    added = asyncio.run(inbound_controllers.add_code_controller(target = (product_id, CodeIn(
        code = 'C-1', presentation = CodePresentation.UNIT, kind = CodeKind.CLIENT)), **common))
    listed = asyncio.run(inbound_controllers.list_codes_controller(
        product_id = product_id, **common))
    read = asyncio.run(inbound_controllers.read_code_controller(value = 'C-1', **common))
    left = asyncio.run(inbound_controllers.remove_code_controller(
        code_id = next(one.code_id for one in added.items if one.code == 'C-1'), **common))

    assert isinstance(added, CodesResponse) and isinstance(listed, CodesResponse)
    assert isinstance(read, ReadOut) and read.product.product_id == product_id
    assert isinstance(left, CodesResponse) and audited[-1] == ('ProductCode', 'DELETE')


def test_the_direct_endpoints_return_their_models(
    db,
    audited
):
    '''A direct receipt and order, the pending ones and VENDER confirming one.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    _warehouse(db)
    body = receipt('NI-9', 10).model_dump(exclude = {'vender_id', 'kind', 'initial_load'})
    received = asyncio.run(direct_controllers.direct_receipt_controller(
        receipt = DocumentBody.model_validate(body), **common))
    sent = order('PD-9', 4).model_dump(exclude = {'vender_id', 'kind'})
    taken = asyncio.run(direct_controllers.direct_order_controller(
        order = OutboundBody.model_validate(sent), **common))
    pending = asyncio.run(direct_controllers.list_pending_controller(**common))
    confirmed = asyncio.run(direct_controllers.confirm_direct_controller(
        confirmation = ConfirmIn(kind = DirectKind.ORDER, document_id = int(taken.order_id),
                                 vender_id = 'PD-9'), **common))

    assert isinstance(received, InboundAccepted) and isinstance(taken, OutboundAccepted)
    assert isinstance(pending, PendingResponse) and len(pending.items) == 2
    assert isinstance(confirmed, ConfirmOut) and audited[-1] == ('DirectDocument', 'CONFIRM')


def test_the_replacement_endpoints_return_their_models(
    db,
    audited
):
    '''A resend with other quantities listed, refused, resent and applied.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    _warehouse(db)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 10), VENDER)
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 12), VENDER)
    listed = asyncio.run(replacement_controllers.list_replacements_controller(
        query = ReplacementQuery(), **common))
    refused = asyncio.run(replacement_controllers.refuse_replacement_controller(
        replacement_id = listed.items[0].replacement_id, **common))
    wms_placement.receive_receipt(db, CLIENT, receipt('NI-1', 14), VENDER)
    pending = asyncio.run(replacement_controllers.list_replacements_controller(
        query = ReplacementQuery(), **common))
    applied = asyncio.run(replacement_controllers.apply_replacement_controller(
        replacement_id = pending.items[0].replacement_id, **common))

    assert isinstance(listed, ReplacementsResponse) and isinstance(refused, ReplacementOut)
    assert isinstance(applied, ReplacementOut) and audited[-1] == ('ReceiptReplacement', 'APPLY')


def test_the_report_endpoints_return_their_models(db):
    '''The receipts and orders of some days, and the indicators.'''
    _warehouse(db)
    days = ReportQuery(date_from = '2026-11-01', date_to = '2026-11-30')
    report = asyncio.run(report_controllers.movements_report_controller(
        db = db, owner = CLIENT, query = days, request = None, current_user = MANAGER))
    found = asyncio.run(report_controllers.get_indicators_controller(
        db = db, owner = CLIENT, query = days, request = None, current_user = MANAGER))
    assert isinstance(report, MovementsReport) and report.documents == []
    assert isinstance(found, Indicators) and found.receipts.documents == 0


def test_the_outbound_endpoints_return_their_models(
    db,
    audited
):
    '''An order with nothing in stock, its status and the warehouse's orders.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    _warehouse(db)
    accepted = asyncio.run(outbound_controllers.receive_outbound_controller(
        order = order('PD-1', 5), **common))
    status = asyncio.run(outbound_controllers.order_status_controller(
        order_id = int(accepted.order_id), **common))
    listed = asyncio.run(outbound_controllers.list_outbound_controller(
        warehouse_id = None, **common))

    assert isinstance(accepted, OutboundAccepted) and isinstance(status, OutboundStatusOut)
    assert isinstance(listed, OutboundListResponse) and listed.items[0].inventory_break
    assert status.reason == INVENTORY_BREAK
    assert audited[-1] == ('OutboundOrder', 'CREATE')


def test_the_movement_endpoints_return_their_models(
    db,
    audited
):
    '''A move, a swap, the kárdex and the vehicles, through the controllers.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    warehouse_id, elements = _stock(db)
    rack1, rack3 = elements[0].locations, elements[1].locations
    moved = asyncio.run(stock_controllers.move_controller(moved = MoveIn(
        from_label = rack1[0].label_id, to_label = rack3[1].label_id, sku = 'NUT-GALL-40',
        lot = 'L-1', quantity = 9), **common))
    swapped = asyncio.run(stock_controllers.swap_controller(swapped = SwapIn(
        first_label = rack1[1].label_id, second_label = rack1[2].label_id), **common))
    kardex = asyncio.run(stock_controllers.list_movements_controller(
        warehouse_id = warehouse_id, **common))

    facility_id = wms.find_warehouse(db, CLIENT, warehouse_id).facility_id
    added = asyncio.run(stock_controllers.create_vehicle_controller(
        target = (facility_id, VehicleIn(name = 'Zorra', capacity_kg = 3000)), **common))
    changed = asyncio.run(stock_controllers.update_vehicle_controller(
        target = (added.vehicle_id, VehicleIn(name = 'Montacargas', capacity_kg = 3000)), **common))
    listed = asyncio.run(stock_controllers.list_vehicles_controller(facility_id = facility_id,
                                                                    **common))
    left = asyncio.run(stock_controllers.remove_vehicle_controller(vehicle_id = added.vehicle_id,
                                                                   **common))

    assert isinstance(moved, MovesDone) and isinstance(swapped, MovesDone)
    assert isinstance(kardex, MovementsResponse) and len(swapped.items) == 2
    assert isinstance(added, VehicleOut) and isinstance(changed, VehicleOut)
    assert isinstance(listed, VehiclesResponse) and isinstance(left, VehiclesResponse)
    assert audited[-5:] == [('Movement', 'RELOCATE'), ('Movement', 'SWAP'), ('Vehicle', 'CREATE'),
                            ('Vehicle', 'UPDATE'), ('Vehicle', 'DELETE')]




def test_the_suggestions_endpoint_returns_its_model(db):
    '''The moves suggested for a warehouse, through the controller.'''
    warehouse_id, _ = _stock(db)
    suggested = asyncio.run(stock_controllers.suggestions_controller(
        db = db, owner = CLIENT, warehouse_id = warehouse_id, request = None,
        current_user = MANAGER))
    assert isinstance(suggested, SuggestionsResponse)

def test_the_labels_endpoint_returns_its_model(
    db,
    monkeypatch
):
    '''The labels of a warehouse, stored through FILES, through the controller.'''
    warehouse_id, _ = _warehouse(db)
    monkeypatch.setattr(wms_labels, 'store_file', lambda key, data, token: key)
    labels = LabelsIn(label_format = LabelFormat.THERMAL)
    printed = asyncio.run(layout_controllers.print_labels_controller(
        db = db, owner = CLIENT, target = (warehouse_id, labels, 'Bearer token'),
        request = None, current_user = MANAGER))
    assert isinstance(printed, LabelsOut) and printed.labels == 6

def test_the_building_endpoints_return_their_models(
    db,
    audited
):
    '''A warehouse put in use, and a facility deleted while being built.'''
    common = {'db': db, 'owner': CLIENT, 'request': None, 'current_user': MANAGER}
    facility = asyncio.run(controllers.create_facility_controller(
        facility = facility_in(), **common))
    other = asyncio.run(controllers.create_facility_controller(
        facility = facility_in('PLANTA-02'), **common))
    warehouse = asyncio.run(controllers.create_warehouse_controller(
        target = (facility.facility_id, warehouse_in(A1)), **common))
    put_in_use(db, warehouse.warehouse_id)
    used = asyncio.run(controllers.set_warehouse_status_controller(
        target = (warehouse.warehouse_id, WarehouseStatusIn(status = WarehouseStatus.IN_USE)),
        **common))
    deleted = asyncio.run(controllers.delete_facility_controller(
        facility_id = other.facility_id, **common))

    assert isinstance(used, WarehouseOut) and used.status is WarehouseStatus.IN_USE
    assert isinstance(deleted, FacilityOut)
    assert audited[-2:] == [('Warehouse', 'STATUS'), ('Facility', 'DELETE')]


@pytest.mark.usefixtures('db')
def test_the_tenant_endpoints_return_their_models(
    monkeypatch,
    audited
):
    '''Created and listed through the controllers, the creation audited.'''
    monkeypatch.setattr(wms_tenants, 'create_database', lambda name: True)
    monkeypatch.setattr(wms_tenants, 'tenant_engine', lambda name: ENGINE)
    common = {'request': None, 'current_user': MANAGER}
    tenant = asyncio.run(members_controllers.create_tenant_controller(
        tenant = TenantIn(client = 'Pruebas DETESIM', subdomain = 'test'), **common))
    listed = asyncio.run(members_controllers.list_tenants_controller(**common))
    assert isinstance(tenant, TenantOut) and tenant.database_name == 'wms_test'
    assert isinstance(listed, TenantsResponse) and len(listed.items) == 1
    assert audited[-1] == ('ClientSubdomain', 'CREATE')
