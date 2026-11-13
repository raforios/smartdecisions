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
from controllers import wms as controllers
from schemas.wms import (
    FacilitiesResponse,
    FacilityOut,
    LayoutVersionsResponse,
    WarehouseOut,
    WarehousesResponse
)
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    A2,
    CLIENT,
    MANAGER,
    _database,
    facility_in,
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
        target = (facility_id, warehouse_in(A2)), **common))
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
    assert isinstance(versions, LayoutVersionsResponse) and len(versions.items) == 4
    assert audited == [('Facility', 'CREATE'), ('Facility', 'UPDATE'), ('Warehouse', 'CREATE'),
                       ('Warehouse', 'UPDATE'), ('Warehouse', 'CREATE'), ('Warehouse', 'DELETE')]
