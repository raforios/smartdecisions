'''
    What each location holds, what runs once a warehouse can, and moving
    between locations: orchestration between the HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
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
from services import wms, wms_initial_load, wms_levels, wms_moves, wms_placement, wms_stock
from services import wms_expiry, wms_suggestions, wms_vehicles

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Warehouse', 'RUN_WAITING', id_field = 'warehouse_id')
async def run_waiting_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> WaitingRun:
    '''
        Runs the receipts and orders waiting for a warehouse in use.
    '''
    return wms_placement.run_waiting(db, owner, warehouse_id, current_user)


@handle_service_errors(SERVICE)
async def warehouse_stock_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> WarehouseStockOut:
    '''
        What each location of a warehouse holds.
    '''
    return wms_stock.warehouse_stock(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Movement', 'RELOCATE')
async def move_controller(
    db: Session,
    owner: str,
    moved: MoveIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MovesDone:
    '''
        Moves part of what a location holds to another one.
    '''
    return wms_moves.move(db, owner, moved, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Movement', 'SWAP')
async def swap_controller(
    db: Session,
    owner: str,
    swapped: SwapIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MovesDone:
    '''
        Exchanges what two locations hold, straight from one to the other.
    '''
    return wms_moves.swap(db, owner, swapped, current_user)


@handle_service_errors(SERVICE)
async def list_movements_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> MovementsResponse:
    '''
        The kárdex of a warehouse.
    '''
    return wms_moves.list_movements(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
async def list_vehicles_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> VehiclesResponse:
    '''
        The vehicles of a facility.
    '''
    return wms_vehicles.list_vehicles(db, wms.find_facility(db, owner, facility_id))


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Vehicle', 'CREATE', id_field = 'vehicle_id')
async def create_vehicle_controller(
    db: Session,
    owner: str,
    target: tuple[int, VehicleIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> VehicleOut:
    '''
        Adds a vehicle to a facility.
    '''
    facility_id, vehicle = target
    return wms_vehicles.create_vehicle(db, wms.find_facility(db, owner, facility_id), vehicle,
                                       current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Vehicle', 'UPDATE', id_field = 'vehicle_id')
async def update_vehicle_controller(
    db: Session,
    owner: str,
    target: tuple[int, VehicleIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> VehicleOut:
    '''
        Changes a vehicle's name or capacity.
    '''
    vehicle_id, vehicle = target
    return wms_vehicles.update_vehicle(db, owner, vehicle_id, vehicle, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Vehicle', 'DELETE')
async def remove_vehicle_controller(
    db: Session,
    owner: str,
    vehicle_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> VehiclesResponse:
    '''
        Takes a vehicle out of use; answers the facility's that are left.
    '''
    facility = wms_vehicles.remove_vehicle(db, owner, vehicle_id, current_user)
    return wms_vehicles.list_vehicles(db, facility)


@handle_service_errors(SERVICE)
async def suggestions_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SuggestionsResponse:
    '''
        The moves suggested to reorganize a warehouse.
    '''
    return wms_suggestions.suggestions(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
async def stock_levels_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> StockLevelsOut:
    '''
        The stock levels of a warehouse's products.
    '''
    return wms_levels.stock_levels(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Movement', 'FOUND')
async def register_found_controller(
    db: Session,
    owner: str,
    found: FoundIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> FoundOut:
    '''
        Registers what the walk of an initial load found in a location.
    '''
    return wms_initial_load.register_found(db, owner, found, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Movement', 'ADJUST')
async def take_back_found_controller(
    db: Session,
    owner: str,
    item: FoundItem,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> FoundOut:
    '''
        Takes back what the walk of an initial load registered by mistake in a location.
    '''
    return wms_initial_load.take_back_found(db, owner, item, current_user)


@handle_service_errors(SERVICE)
async def initial_load_controller(
    db: Session,
    owner: str,
    warehouse_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InitialLoadOut:
    '''
        The progress of a warehouse's initial load and its differences with VENDER.
    '''
    return wms_initial_load.initial_load(db, owner, warehouse_id)


@handle_service_errors(SERVICE)
async def expiry_ranges_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpiryRanges:
    '''
        The company's expiry ranges.
    '''
    return wms_expiry.expiry_ranges(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ExpiryRanges', 'UPDATE')
async def save_expiry_ranges_controller(
    db: Session,
    owner: str,
    ranges: ExpiryRanges,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpiryRanges:
    '''
        Keeps the company's own expiry ranges.
    '''
    return wms_expiry.save_expiry_ranges(db, owner, ranges)
