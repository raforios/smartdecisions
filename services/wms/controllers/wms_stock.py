'''
    Placing what was received and what each location holds: orchestration
    between the HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms_inbound import InboundStatusOut
from schemas.wms_stock import (
    MoveIn,
    MovementsResponse,
    PlacementIn,
    PlacementProposal,
    SwapIn,
    WarehouseStockOut
)
from services import wms_moves, wms_placement, wms_stock

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def propose_placement_controller(
    db: Session,
    owner: str,
    target: tuple[int, int, str | None],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PlacementProposal:
    '''
        How much of a line fits where it was dropped, and where the rest would go.
    '''
    request_id, line_number, label_id = target
    return wms_placement.propose(db, owner, (request_id, line_number), label_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Placement', 'CREATE', id_field = 'request_id')
async def place_controller(
    db: Session,
    owner: str,
    target: tuple[int, PlacementIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> InboundStatusOut:
    '''
        Places part or all of a line where the warehouse decided.
    '''
    request_id, placement = target
    return wms_placement.place(db, owner, request_id, placement, current_user)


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
) -> MovementsResponse:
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
) -> MovementsResponse:
    '''
        Exchanges what two locations hold through the pivot area.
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
