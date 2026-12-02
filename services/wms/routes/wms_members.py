'''
    Who works in each facility, and who is calling: HTTP layer.

    Every router of the service loads the caller first (`load_caller`), so
    finding a facility or a warehouse already knows what the caller sees.
    Only the company's managers give and take roles.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Header, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_payload, get_current_user, require_roles
from controllers.wms_members import (
    caller_controller,
    list_members_controller,
    remove_member_controller,
    save_member_controller
)
from schemas.wms import CallerOut, MemberIn, MemberOut, MembersResponse
from services import wms_members
from services.wms_members import MANAGERS

FACILITY_ID = Path(..., ge = 1, description = 'The facility.')


async def load_caller(
    payload: dict = Depends(get_current_payload),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    origin: str | None = Header(None)
) -> None:
    '''
        Works out who is calling and what they see, for the whole request,
        once the portal it comes from is the company's.
    '''
    wms_members.check_origin(db, payload.get('client') or payload['email'], origin)
    wms_members.load_caller(db, payload)


router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Members'],
                   dependencies = [Depends(load_caller)])


def member_target(
    facility_id: int = FACILITY_ID,
    member: MemberIn = Body(...)
) -> tuple[int, MemberIn]:
    '''
        Which facility and which user, with the role.

        Returns:
            tuple[int, MemberIn]: What the controller receives.
    '''
    return facility_id, member


def removal_target(
    facility_id: int = FACILITY_ID,
    email: str = Path(..., min_length = 3, max_length = 120, description = 'The user.')
) -> tuple[int, str]:
    '''
        Which facility and which user leaves it.

        Returns:
            tuple[int, str]: What the controller receives.
    '''
    return facility_id, email


@router.get('/me', response_model = CallerOut)
async def caller_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> CallerOut:
    ''' Endpoint for who is calling and which facilities they see. '''
    return await caller_controller(db = db, owner = owner, request = request,
                                   current_user = current_user)


@router.get('/facilities/{facility_id}/members', response_model = MembersResponse)
async def list_members_endpoint(
    request: Request,
    facility_id: int = FACILITY_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MembersResponse:
    ''' Endpoint for the people working in a facility. '''
    return await list_members_controller(db = db, owner = owner, facility_id = facility_id,
                                         request = request, current_user = current_user)


@router.put('/facilities/{facility_id}/members', response_model = MemberOut)
async def save_member_endpoint(
    request: Request,
    target: tuple[int, MemberIn] = Depends(member_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> MemberOut:
    ''' Endpoint to give a user a role in a facility. '''
    message = f'{current_user} gives {target[1].user_email} a role in facility {target[0]}.'
    logger.info(message)
    return await save_member_controller(db = db, owner = owner, target = target,
                                        request = request, current_user = current_user)


@router.delete('/facilities/{facility_id}/members/{email}', response_model = MembersResponse)
async def remove_member_endpoint(
    request: Request,
    target: tuple[int, str] = Depends(removal_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> MembersResponse:
    ''' Endpoint to take a user out of a facility. '''
    message = f'{current_user} takes {target[1]} out of facility {target[0]}.'
    logger.info(message)
    return await remove_member_controller(db = db, owner = owner, target = target,
                                          request = request, current_user = current_user)
