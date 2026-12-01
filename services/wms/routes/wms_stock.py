'''
    What each location holds, what runs once a warehouse can, and moving
    between locations: HTTP layer.

    Anybody of the client runs what waits and reads the stock: the warehouse
    operators do it. Only the managers set the company's expiry ranges. The
    client is the company the token names.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.wms_stock import (
    create_vehicle_controller,
    expiry_ranges_controller,
    initial_load_controller,
    list_movements_controller,
    list_vehicles_controller,
    move_controller,
    register_found_controller,
    remove_vehicle_controller,
    run_waiting_controller,
    save_expiry_ranges_controller,
    stock_levels_controller,
    suggestions_controller,
    swap_controller,
    take_back_found_controller,
    update_vehicle_controller,
    warehouse_stock_controller
)
from routes.wms import MANAGERS, WAREHOUSE_ID
from routes.wms_members import load_caller
from schemas.wms_initial_load import FoundIn, FoundItem, FoundOut, InitialLoadOut
from schemas.wms_stock import (
    ExpiryRanges,
    MoveIn,
    MovementsResponse,
    MovesDone,
    StockLevelsOut,
    SuggestionsResponse,
    SwapIn,
    VehicleIn,
    VehicleOut,
    VehiclesResponse,
    WaitingRun,
    WarehouseStockOut
)

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Stock'],
                   dependencies = [Depends(load_caller)])

FACILITY_ID = Path(..., ge = 1, description = 'The facility.')
VEHICLE_ID = Path(..., ge = 1, description = 'The vehicle.')


@router.post('/warehouses/{warehouse_id}/run-waiting', response_model = WaitingRun)
async def run_waiting_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> WaitingRun:
    ''' Endpoint to run the receipts and orders waiting for a warehouse in use. '''
    message = f'{current_user} runs what waits for warehouse {warehouse_id}.'
    logger.info(message)
    return await run_waiting_controller(db = db, owner = owner, warehouse_id = warehouse_id,
                                        request = request, current_user = current_user)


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


@router.post('/initial-load/found', response_model = FoundOut)
async def register_found_endpoint(
    request: Request,
    found: FoundIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> FoundOut:
    ''' Endpoint to register what the walk of an initial load found in a location. '''
    message = f'{current_user} found {found.sku} in {found.label_id} for {owner}.'
    logger.info(message)
    return await register_found_controller(
        db = db, owner = owner, found = found, request = request, current_user = current_user
    )


@router.post('/initial-load/found/take-back', response_model = FoundOut)
async def take_back_found_endpoint(
    request: Request,
    item: FoundItem,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> FoundOut:
    ''' Endpoint to take back what the walk of an initial load registered by mistake. '''
    message = f'{current_user} takes back {item.sku} from {item.label_id} for {owner}.'
    logger.info(message)
    return await take_back_found_controller(
        db = db, owner = owner, item = item, request = request, current_user = current_user
    )


@router.get('/warehouses/{warehouse_id}/initial-load', response_model = InitialLoadOut)
async def initial_load_endpoint(
    request: Request,
    warehouse_id: int = WAREHOUSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InitialLoadOut:
    ''' Endpoint for the progress of a warehouse's initial load and its differences with VENDER. '''
    return await initial_load_controller(
        db = db, owner = owner, warehouse_id = warehouse_id,
        request = request, current_user = current_user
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


@router.get('/expiry-ranges', response_model = ExpiryRanges)
async def expiry_ranges_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ExpiryRanges:
    ''' Endpoint for the days that split the company's expiry lights. '''
    return await expiry_ranges_controller(db = db, owner = owner, request = request,
                                          current_user = current_user)


@router.put('/expiry-ranges', response_model = ExpiryRanges)
async def save_expiry_ranges_endpoint(
    request: Request,
    ranges: ExpiryRanges,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ExpiryRanges:
    ''' Endpoint to keep the company's own expiry ranges. '''
    message = (f'{current_user} sets the expiry ranges of {owner}: '
               f'{ranges.green_days} and {ranges.red_days} days.')
    logger.info(message)
    return await save_expiry_ranges_controller(db = db, owner = owner, ranges = ranges,
                                               request = request, current_user = current_user)
