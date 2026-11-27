'''
    The reports between two dates: receipts and dispatch orders, to compare
    with VENDER, and the warehouse's indicators. HTTP layer.

    Anybody of the client reads it; someone working in a facility, only of
    its warehouses.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Request

from core.db_connection import GET_DB_TRANSACTION
from core.security import get_current_owner, get_current_user
from controllers.wms_report import get_indicators_controller, movements_report_controller
from routes.wms_members import load_caller
from schemas.wms_indicators import Indicators
from schemas.wms_report import MovementsReport, ReportQuery

router = APIRouter(prefix = '/v1/wms/reports', tags = ['WMS — Reports'],
                   dependencies = [Depends(load_caller)])


@router.get('/movements', response_model = MovementsReport)
async def movements_report_endpoint(
    request: Request,
    query: ReportQuery = Depends(),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> MovementsReport:
    ''' Endpoint for the receipts and orders between two dates, by document and by product. '''
    return await movements_report_controller(
        db = db, owner = owner, query = query, request = request, current_user = current_user
    )


@router.get('/indicators', response_model = Indicators)
async def indicators_endpoint(
    request: Request,
    query: ReportQuery = Depends(),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> Indicators:
    ''' Endpoint for the warehouse's indicators between two dates. '''
    return await get_indicators_controller(
        db = db, owner = owner, query = query, request = request, current_user = current_user
    )
