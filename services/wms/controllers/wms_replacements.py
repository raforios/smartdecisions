'''
    The warehouse deciding on a receipt VENDER resent with other quantities:
    orchestration between the HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms_replacements import ReplacementOut, ReplacementQuery, ReplacementsResponse
from services import wms_replacement_decisions

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def list_replacements_controller(
    db: Session,
    owner: str,
    query: ReplacementQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ReplacementsResponse:
    '''
        The replacements in one state.
    '''
    return wms_replacement_decisions.list_replacements(db, owner, query)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ReceiptReplacement', 'APPLY', id_field = 'replacement_id')
async def apply_replacement_controller(
    db: Session,
    owner: str,
    replacement_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ReplacementOut:
    '''
        The warehouse confirms a replacement: it replaces the receipt.
    '''
    return wms_replacement_decisions.apply_replacement(db, owner, replacement_id, current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ReceiptReplacement', 'REFUSE', id_field = 'replacement_id')
async def refuse_replacement_controller(
    db: Session,
    owner: str,
    replacement_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ReplacementOut:
    '''
        The warehouse refuses a replacement: it stays as an inconsistency.
    '''
    return wms_replacement_decisions.refuse_replacement(db, owner, replacement_id, current_user)
