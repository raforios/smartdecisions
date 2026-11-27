'''
    The reports between two dates: receipts and dispatch orders, and the
    warehouse's indicators. Orchestration between the HTTP layer and the
    services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import handle_service_errors
from schemas.wms_indicators import Indicators
from schemas.wms_report import MovementsReport, ReportQuery
from services import wms_indicators, wms_report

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


@handle_service_errors(SERVICE)
async def get_indicators_controller(
    db: Session,
    owner: str,
    query: ReportQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> Indicators:
    '''
        The warehouse's indicators between two dates.
    '''
    return wms_indicators.indicators(db, owner, query)
