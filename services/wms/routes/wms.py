'''
    WMS: HTTP layer.

    Every route lives under `/v1/wms`, the prefix the gateway sends to this
    Lambda. The client is the company the token names, never a parameter.
    Each user reads the facility they work in, the company's managers (ADMIN,
    MANAGER) all of them. The managers create and delete facilities; a
    facility's layout (its ground, its warehouses, their status) is also
    drawn by its person in charge, which the service checks.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.wms import (
    create_facility_controller,
    delete_facility_controller,
    create_warehouse_controller,
    get_facility_controller,
    list_facilities_controller,
    list_layout_versions_controller,
    list_warehouses_controller,
    remove_warehouse_controller,
    match_vender_warehouse_controller,
    set_warehouse_status_controller,
    update_facility_controller,
    update_warehouse_controller
)
from routes.wms_members import load_caller
from services.wms_members import MANAGERS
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

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Layout'],
                   dependencies = [Depends(load_caller)])


FACILITY_ID = Path(..., ge = 1, description = 'The facility.')
WAREHOUSE_ID = Path(..., ge = 1, description = 'The warehouse.')


def facility_target(
    facility_id: int = FACILITY_ID,
    facility: FacilityIn = Body(...)
) -> tuple[int, FacilityIn]:
    '''
        Which facility changes and how.

        Returns:
            tuple[int, FacilityIn]: What the controller receives.
    '''
    return facility_id, facility


def new_warehouse_target(
    facility_id: int = FACILITY_ID,
    warehouse: WarehouseIn = Body(...)
) -> tuple[int, WarehouseIn]:
    '''
        Which facility receives the warehouse, and the warehouse.

        Returns:
            tuple[int, WarehouseIn]: What the controller receives.
    '''
    return facility_id, warehouse


def warehouse_target(
    warehouse_id: int = WAREHOUSE_ID,
    warehouse: WarehouseIn = Body(...)
) -> tuple[int, WarehouseIn]:
    '''
        Which warehouse changes and how.

        Returns:
            tuple[int, WarehouseIn]: What the controller receives.
    '''
    return warehouse_id, warehouse


@router.get('/facilities', response_model = FacilitiesResponse)
async def list_facilities_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> FacilitiesResponse:
    ''' Endpoint for the client's facilities. '''
    return await list_facilities_controller(
        db = db, owner = owner, request = request, current_user = current_user
    )


@router.post('/facilities', response_model = FacilityOut, status_code = status.HTTP_201_CREATED)
async def create_facility_endpoint(
    request: Request,
    facility: FacilityIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> FacilityOut:
    ''' Endpoint to register a facility with its ground. '''
    message = f'{current_user} registers facility {facility.code} for {owner}.'
    logger.info(message)
    return await create_facility_controller(
        db = db, owner = owner, facility = facility, request = request, current_user = current_user
    )


@router.get('/facilities/{facility_id}', response_model = FacilityOut)
async def get_facility_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> FacilityOut:
    ''' Endpoint for one facility. '''
    return await get_facility_controller(
        db = db, owner = owner, facility_id = facility_id,
        request = request, current_user = current_user
    )


@router.put('/facilities/{facility_id}', response_model = FacilityOut)
async def update_facility_endpoint(
    request: Request,
    target: tuple[int, FacilityIn] = Depends(facility_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> FacilityOut:
    ''' Endpoint to correct a facility or reshape its ground. '''
    message = f'{current_user} corrects facility {target[0]} of {owner}.'
    logger.info(message)
    return await update_facility_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/facilities/{facility_id}/warehouses', response_model = WarehousesResponse)
async def list_warehouses_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehousesResponse:
    ''' Endpoint for the warehouses of a facility. '''
    return await list_warehouses_controller(
        db = db, owner = owner, facility_id = facility_id,
        request = request, current_user = current_user
    )


@router.post('/facilities/{facility_id}/warehouses', response_model = WarehouseOut,
             status_code = status.HTTP_201_CREATED)
async def create_warehouse_endpoint(
    request: Request,
    target: tuple[int, WarehouseIn] = Depends(new_warehouse_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseOut:
    ''' Endpoint to add a warehouse to a facility's plan. '''
    message = f'{current_user} adds warehouse {target[1].name} to facility {target[0]}.'
    logger.info(message)
    return await create_warehouse_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.put('/warehouses/{warehouse_id}', response_model = WarehouseOut)
async def update_warehouse_endpoint(
    request: Request,
    target: tuple[int, WarehouseIn] = Depends(warehouse_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseOut:
    ''' Endpoint to rename, change the height of or reshape a warehouse. '''
    message = f'{current_user} changes warehouse {target[0]} of {owner}.'
    logger.info(message)
    return await update_warehouse_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.delete('/warehouses/{warehouse_id}', response_model = WarehouseOut)
async def remove_warehouse_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseOut:
    ''' Endpoint to take a warehouse off the plan. '''
    message = f'{current_user} removes warehouse {warehouse_id} of {owner}.'
    logger.info(message)
    return await remove_warehouse_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
    )


@router.get('/facilities/{facility_id}/layout-versions', response_model = LayoutVersionsResponse)
async def list_layout_versions_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> LayoutVersionsResponse:
    ''' Endpoint for the saved versions of a facility's plan. '''
    return await list_layout_versions_controller(
        db = db, owner = owner, facility_id = facility_id,
        request = request, current_user = current_user
    )


def status_target(
    warehouse_id: int = WAREHOUSE_ID,
    new_status: WarehouseStatusIn = Body(...)
) -> tuple[int, WarehouseStatusIn]:
    '''
        Which warehouse changes status, and to which.

        Returns:
            tuple[int, WarehouseStatusIn]: What the controller receives.
    '''
    return warehouse_id, new_status


@router.delete('/facilities/{facility_id}', response_model = FacilityOut)
async def delete_facility_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> FacilityOut:
    ''' Endpoint to delete a facility being built, with its warehouses. '''
    message = f'{current_user} deletes facility {facility_id} of {owner}.'
    logger.info(message)
    return await delete_facility_controller(
        db = db, owner = owner, facility_id = facility_id,
        request = request, current_user = current_user
    )


@router.put('/warehouses/{warehouse_id}/status', response_model = WarehouseOut)
async def set_warehouse_status_endpoint(
    request: Request,
    target: tuple[int, WarehouseStatusIn] = Depends(status_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseOut:
    ''' Endpoint to put a warehouse in use, or back to being built when empty. '''
    message = f'{current_user} sets warehouse {target[0]} of {owner} as {target[1].status.value}.'
    logger.info(message)
    return await set_warehouse_status_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


def vender_match_target(
    warehouse_id: int = WAREHOUSE_ID,
    match: VenderMatchIn = Body(...)
) -> tuple[int, VenderMatchIn]:
    '''
        Which warehouse is matched, and to which of VENDER's.

        Returns:
            tuple[int, VenderMatchIn]: What the controller receives.
    '''
    return warehouse_id, match


@router.put('/warehouses/{warehouse_id}/vender-warehouse', response_model = WarehouseOut)
async def match_vender_warehouse_endpoint(
    request: Request,
    target: tuple[int, VenderMatchIn] = Depends(vender_match_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseOut:
    ''' Endpoint to match a warehouse of the layout to one of VENDER's. '''
    message = (f'{current_user} matches warehouse {target[0]} of {owner} to VENDER warehouse '
               f'{target[1].vender_warehouse_id}.')
    logger.info(message)
    return await match_vender_warehouse_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )
