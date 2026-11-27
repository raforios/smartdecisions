'''
    The report of receipts and dispatch orders between two dates:
    orchestration between the HTTP layer and the services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import handle_service_errors
from schemas.wms_report import MovementsReport, ReportQuery
from services import wms_report

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def movements_report_controller(
    db: Session,
    owner: str,
    query: ReportQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> MovementsReport:
    '''
        The receipts and orders between two dates, by document and by product.
    '''
    return wms_report.movements_report(db, owner, query)
