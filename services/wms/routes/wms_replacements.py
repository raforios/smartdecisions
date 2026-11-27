'''
    The warehouse deciding on a receipt VENDER resent with other quantities:
    HTTP layer.

    The person in charge or an operator of the facility confirms or refuses
    each one; the company's managers decide on any.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user
from controllers.wms_replacements import (
    apply_replacement_controller,
    list_replacements_controller,
    refuse_replacement_controller
)
from routes.wms_members import load_caller
from schemas.wms_replacements import ReplacementOut, ReplacementQuery, ReplacementsResponse

router = APIRouter(prefix = '/v1/wms/replacements', tags = ['WMS — Receipt replacements'],
                   dependencies = [Depends(load_caller)])


@router.get('', response_model = ReplacementsResponse)
async def list_replacements_endpoint(
    request: Request,
    query: ReplacementQuery = Depends(),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReplacementsResponse:
    ''' Endpoint for the replacements in one state, the pending ones by default. '''
    return await list_replacements_controller(
        db = db, owner = owner, query = query, request = request, current_user = current_user
    )


@router.post('/{replacement_id}/apply', response_model = ReplacementOut)
async def apply_replacement_endpoint(
    request: Request,
    replacement_id: int = Path(..., ge = 1),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReplacementOut:
    ''' Endpoint for the warehouse to confirm a replacement. '''
    message = f'{current_user} applies replacement {replacement_id} of {owner}.'
    logger.info(message)
    return await apply_replacement_controller(
        db = db, owner = owner, replacement_id = replacement_id, request = request,
        current_user = current_user
    )


@router.post('/{replacement_id}/refuse', response_model = ReplacementOut)
async def refuse_replacement_endpoint(
    request: Request,
    replacement_id: int = Path(..., ge = 1),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ReplacementOut:
    ''' Endpoint for the warehouse to refuse a replacement. '''
    message = f'{current_user} refuses replacement {replacement_id} of {owner}.'
    logger.info(message)
    return await refuse_replacement_controller(
        db = db, owner = owner, replacement_id = replacement_id, request = request,
        current_user = current_user
    )
