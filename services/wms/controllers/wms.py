'''
    The layout of the client's facilities: orchestration between the HTTP
    layer and the services.

    Every controller carries `@handle_service_errors`, and every one that
    changes something carries `@audit_event`, so who outlined, reshaped or
    removed a facility or a warehouse is on record.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms import (
    FacilitiesResponse,
    FacilityIn,
    FacilityOut,
    LayoutVersionsResponse,
    WarehouseIn,
    WarehouseOut,
    WarehousesResponse,
    WarehouseStatusIn,
    VenderMatchIn
)
from services import wms, wms_history, wms_status, wms_warehouses

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def list_facilities_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> FacilitiesResponse:
    '''
        The client's facilities.
    '''
    return wms.list_facilities(db, owner)


@handle_service_errors(SERVICE)
async def get_facility_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> FacilityOut:
    '''
        One facility with its ground and measures.
    '''
    return wms.get_facility(db, owner, facility_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Facility', 'CREATE', id_field = 'facility_id')
async def create_facility_controller(
    db: Session,
    owner: str,
    facility: FacilityIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> FacilityOut:
    '''
        Registers a facility with its closed ground.
    '''
    return wms.create_facility(db, owner, facility, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Facility', 'UPDATE', id_field = 'facility_id')
async def update_facility_controller(
    db: Session,
    owner: str,
    target: tuple[int, FacilityIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> FacilityOut:
    '''
        Corrects a facility's data or reshapes its ground.
    '''
    facility_id, facility = target
    return wms.update_facility(db, owner, facility_id, facility, current_user)


@handle_service_errors(SERVICE)
async def list_warehouses_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> WarehousesResponse:
    '''
        The facility's warehouses.
    '''
    return wms_warehouses.list_warehouses(db, owner, facility_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'CREATE', id_field = 'warehouse_id')
async def create_warehouse_controller(
    db: Session,
    owner: str,
    target: tuple[int, WarehouseIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WarehouseOut:
    '''
        Adds a warehouse to the facility's plan.
    '''
    facility_id, warehouse = target
    return wms_warehouses.create_warehouse(db, owner, facility_id, warehouse, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'UPDATE', id_field = 'warehouse_id')
async def update_warehouse_controller(
    db: Session,
    owner: str,
    target: tuple[int, WarehouseIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WarehouseOut:
    '''
        Renames, changes the height of or reshapes a warehouse.
    '''
    warehouse_id, warehouse = target
    return wms_warehouses.update_warehouse(db, owner, warehouse_id, warehouse, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'DELETE', id_field = 'warehouse_id')
async def remove_warehouse_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WarehouseOut:
    '''
        Takes a warehouse off the plan.
    '''
    return wms_warehouses.remove_warehouse(db, owner, warehouse_id, current_user)


@handle_service_errors(SERVICE)
async def list_layout_versions_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> LayoutVersionsResponse:
    '''
        The versions of a facility's plan.
    '''
    return wms_history.list_versions(db, owner, facility_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Facility', 'DELETE', id_field = 'facility_id')
async def delete_facility_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> FacilityOut:
    '''
        Deletes a facility with its warehouses, when none is in use.
    '''
    return wms.delete_facility(db, owner, facility_id, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'STATUS', id_field = 'warehouse_id')
async def set_warehouse_status_controller(
    db: Session,
    owner: str,
    target: tuple[int, WarehouseStatusIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WarehouseOut:
    '''
        Puts a warehouse in use, or back to being built when it is empty.
    '''
    warehouse_id, status = target
    return wms_status.set_status(db, owner, warehouse_id, status, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'UPDATE', id_field = 'warehouse_id')
async def match_vender_warehouse_controller(
    db: Session,
    owner: str,
    target: tuple[int, VenderMatchIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WarehouseOut:
    '''
        Matches a warehouse of the layout to one of VENDER's.
    '''
    return wms_warehouses.match_vender_warehouse(db, owner, target, current_user)
