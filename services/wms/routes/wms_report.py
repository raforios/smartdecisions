'''
    The report of receipts and dispatch orders between two dates, to compare
    with VENDER: HTTP layer.

    Anybody of the client reads it; someone working in a facility, only of
    its warehouses.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, Request

from core.db_connection import GET_DB_TRANSACTION
from core.security import get_current_owner, get_current_user
from controllers.wms_report import movements_report_controller
from routes.wms_members import load_caller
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
