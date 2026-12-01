'''
    Electronic invoicing with the SIN: orchestration between the HTTP layer
    and the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and the one that rewrites the stored catalogues
    carries `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.queued_requests import is_queued
from core.utils import audit_event, handle_service_errors
from schemas.billing_siat import (
    CatalogOut,
    CatalogsSyncResponse,
    ContingencyIn,
    ContingencyStatus,
    RecoveryOut,
    SiatCatalog,
    SiatCodesOut
)
from services import billing_contingency, billing_invoice_submit, billing_siat_codes

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def current_codes_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> SiatCodesOut:
    '''
        The CUIS and CUFD in force, renewed when missing or expired.
    '''
    return billing_siat_codes.current_codes(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SiatCatalog', 'SYNC')
async def sync_catalogs_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CatalogsSyncResponse:
    '''
        Brings every catalogue from the tax office and stores it.
    '''
    return billing_siat_codes.sync_catalogs(db, owner)


@handle_service_errors(SERVICE)
async def get_catalog_controller(
    db: Session,
    owner: str,
    catalog: SiatCatalog,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CatalogOut:
    '''
        One stored catalogue.
    '''
    return billing_siat_codes.get_catalog(db, owner, catalog)


@handle_service_errors(SERVICE)
async def contingency_status_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ContingencyStatus:
    '''
        Whether the shop's point of sale is issuing offline.
    '''
    return billing_contingency.contingency_status(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SiatContingency', 'START')
async def start_contingency_controller(
    db: Session,
    owner: str,
    contingency: ContingencyIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ContingencyStatus:
    '''
        Enters contingency by hand.
    '''
    return billing_contingency.start_contingency(db, owner, contingency.event)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'SiatContingency', 'RECOVER')
async def recover_controller(
    db: Session,
    owner: str,
    request: Request,
    current_user: str # pylint: disable=unused-argument
) -> RecoveryOut:
    '''
        Leaves contingency now, without waiting for the scheduled run: asked
        by hand it goes to the queue, and from the queue it runs.
    '''
    if request is not None and is_queued(request):
        return billing_contingency.recover(db, owner)
    return billing_invoice_submit.queue_recovery(db, owner, request)
