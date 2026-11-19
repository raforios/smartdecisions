'''
    Placing what was received and what each location holds: HTTP layer.

    Anybody of the client places a receipt and reads the stock: the
    warehouse operators do it. The client is the company the token names.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_stock import (
    create_vehicle_controller,
    list_movements_controller,
    list_vehicles_controller,
    move_controller,
    place_controller,
    propose_placement_controller,
    remove_vehicle_controller,
    stock_levels_controller,
    suggestions_controller,
    swap_controller,
    update_vehicle_controller,
    warehouse_stock_controller
)
from routes.wms import WAREHOUSE_ID
from routes.wms_members import load_caller
from schemas.wms_inbound import InboundStatusOut
from schemas.wms_stock import (
    MoveIn,
    MovementsResponse,
    MovesDone,
    PlacementIn,
    PlacementProposal,
    StockLevelsOut,
    SuggestionsResponse,
    SwapIn,
    VehicleIn,
    VehicleOut,
    VehiclesResponse,
    WarehouseStockOut
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Stock'],
                   dependencies = [Depends(load_caller)])

REQUEST_ID = Path(..., ge = 1, description = 'The receipt.')
FACILITY_ID = Path(..., ge = 1, description = 'The facility.')
VEHICLE_ID = Path(..., ge = 1, description = 'The vehicle.')


def proposal_target(
    request_id: int = REQUEST_ID,
    line_number: int = Path(..., ge = 1),
    label_id: str | None = Query(None, max_length = 36, description = 'Where it was dropped.')
) -> tuple[int, int, str | None]:
    '''
        The receipt, the line and the location it was dropped on.

        Returns:
            tuple[int, int, str | None]: What the controller receives.
    '''
    return request_id, line_number, label_id


def placement_target(
    request_id: int = REQUEST_ID,
    placement: PlacementIn = Body(...)
) -> tuple[int, PlacementIn]:
    '''
        The receipt and where its line goes.

        Returns:
            tuple[int, PlacementIn]: What the controller receives.
    '''
    return request_id, placement


@router.get('/inbound/{request_id}/lines/{line_number}/proposal',
            response_model = PlacementProposal)
async def propose_placement_endpoint(
    request: Request,
    target: tuple[int, int, str | None] = Depends(proposal_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> PlacementProposal:
    ''' Endpoint for how much of a line fits where it was dropped, and where the rest would go. '''
    return await propose_placement_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.post('/inbound/{request_id}/placements', response_model = InboundStatusOut)
async def place_endpoint(
    request: Request,
    target: tuple[int, PlacementIn] = Depends(placement_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InboundStatusOut:
    ''' Endpoint to place part or all of a line of a receipt. '''
    message = f'{current_user} places line {target[1].line_number} of receipt {target[0]}.'
    logger.info(message)
    return await place_controller(
        db = db, owner = owner, target = target, request = request, current_user = current_user
    )


@router.get('/warehouses/{warehouse_id}/stock', response_model = WarehouseStockOut)
async def warehouse_stock_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WarehouseStockOut:
    ''' Endpoint for what each location of a warehouse holds. '''
    return await warehouse_stock_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
    )


@router.post('/movements', response_model = MovesDone)
async def move_endpoint(
    request: Request,
    moved: MoveIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MovesDone:
    ''' Endpoint to move part of what a location holds to another one. '''
    message = f'{current_user} moves {moved.quantity} of {moved.sku} for {owner}.'
    logger.info(message)
    return await move_controller(
        db = db, owner = owner, moved = moved, request = request, current_user = current_user
    )


@router.post('/movements/swap', response_model = MovesDone)
async def swap_endpoint(
    request: Request,
    swapped: SwapIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MovesDone:
    ''' Endpoint to exchange what two locations hold, straight from one to the other. '''
    message = f'{current_user} swaps two locations for {owner}.'
    logger.info(message)
    return await swap_controller(
        db = db, owner = owner, swapped = swapped, request = request, current_user = current_user
    )


@router.get('/warehouses/{warehouse_id}/movements', response_model = MovementsResponse)
async def list_movements_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MovementsResponse:
    ''' Endpoint for the kárdex of a warehouse. '''
    return await list_movements_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
    )


def new_vehicle_target(
    facility_id: int = FACILITY_ID,
    vehicle: VehicleIn = Body(...)
) -> tuple[int, VehicleIn]:
    '''
        Which facility gets the vehicle.

        Returns:
            tuple[int, VehicleIn]: What the controller receives.
    '''
    return facility_id, vehicle


def vehicle_target(
    vehicle_id: int = VEHICLE_ID,
    vehicle: VehicleIn = Body(...)
) -> tuple[int, VehicleIn]:
    '''
        Which vehicle changes, and how.

        Returns:
            tuple[int, VehicleIn]: What the controller receives.
    '''
    return vehicle_id, vehicle


@router.get('/facilities/{facility_id}/vehicles', response_model = VehiclesResponse)
async def list_vehicles_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> VehiclesResponse:
    ''' Endpoint for the vehicles of a facility. '''
    return await list_vehicles_controller(db = db, owner = owner, facility_id = facility_id,
                                          request = request, current_user = current_user)


@router.post('/facilities/{facility_id}/vehicles', response_model = VehicleOut)
async def create_vehicle_endpoint(
    request: Request,
    target: tuple[int, VehicleIn] = Depends(new_vehicle_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> VehicleOut:
    ''' Endpoint to add a vehicle to a facility. '''
    message = f'{current_user} adds vehicle {target[1].name} to facility {target[0]}.'
    logger.info(message)
    return await create_vehicle_controller(db = db, owner = owner, target = target,
                                           request = request, current_user = current_user)


@router.put('/vehicles/{vehicle_id}', response_model = VehicleOut)
async def update_vehicle_endpoint(
    request: Request,
    target: tuple[int, VehicleIn] = Depends(vehicle_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> VehicleOut:
    ''' Endpoint to change a vehicle's name or capacity. '''
    message = f'{current_user} changes vehicle {target[0]}.'
    logger.info(message)
    return await update_vehicle_controller(db = db, owner = owner, target = target,
                                           request = request, current_user = current_user)


@router.delete('/vehicles/{vehicle_id}', response_model = VehiclesResponse)
async def remove_vehicle_endpoint(
    request: Request,
    vehicle_id: int = VEHICLE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> VehiclesResponse:
    ''' Endpoint to take a vehicle out of use. '''
    message = f'{current_user} takes vehicle {vehicle_id} out of use.'
    logger.info(message)
    return await remove_vehicle_controller(db = db, owner = owner, vehicle_id = vehicle_id,
                                           request = request, current_user = current_user)


@router.get('/warehouses/{warehouse_id}/suggestions', response_model = SuggestionsResponse)
async def suggestions_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> SuggestionsResponse:
    ''' Endpoint for the moves suggested to reorganize a warehouse. '''
    return await suggestions_controller(db = db, owner = owner, warehouse_id = warehouse_id,
                                        request = request, current_user = current_user)


@router.get('/warehouses/{warehouse_id}/stock-levels', response_model = StockLevelsOut)
async def stock_levels_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> StockLevelsOut:
    ''' Endpoint for the stock alarm of a warehouse for sale. '''
    return await stock_levels_controller(db = db, owner = owner, warehouse_id = warehouse_id,
                                         request = request, current_user = current_user)
