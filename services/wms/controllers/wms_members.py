'''
    Who works in each facility: orchestration between the HTTP layer and the
    services.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.wms import CallerOut, MemberIn, MemberOut, MembersResponse, TenantIn, TenantOut
from schemas.wms import TenantsResponse
from services import wms, wms_members, wms_tenants

SERVICE = 'WMS'


@handle_service_errors(SERVICE)
async def caller_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> CallerOut:
    '''
        Who is calling, what they see and how the portal looks for them.
    '''
    return wms_members.caller_out(db, owner)


@handle_service_errors(SERVICE)
async def list_members_controller(
    db: Session,
    owner: str,
    facility_id: int,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> MembersResponse:
    '''
        The people working in a facility.
    '''
    return wms_members.list_members(db, wms.find_facility(db, owner, facility_id))


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'FacilityMember', 'UPDATE', id_field = 'user_email')
async def save_member_controller(
    db: Session,
    owner: str,
    target: tuple[int, MemberIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MemberOut:
    '''
        Gives a user a role in a facility.
    '''
    facility_id, member = target
    return wms_members.save_member(db, wms.find_facility(db, owner, facility_id), member,
                                   current_user)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'FacilityMember', 'DELETE')
async def remove_member_controller(
    db: Session,
    owner: str,
    target: tuple[int, str],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> MembersResponse:
    '''
        Takes a user out of a facility; answers who is left.
    '''
    facility_id, email = target
    facility = wms.find_facility(db, owner, facility_id)
    wms_members.remove_member(db, facility, email, current_user)
    return wms_members.list_members(db, facility)


@handle_service_errors(SERVICE)
async def list_tenants_controller(
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> TenantsResponse:
    '''
        The companies with their own portal and database.
    '''
    return wms_tenants.list_tenants()


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ClientSubdomain', 'CREATE', id_field = 'subdomain')
async def create_tenant_controller(
    tenant: TenantIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> TenantOut:
    '''
        Gives a company of the partner's channel its own portal and database.
    '''
    return wms_tenants.create_tenant(tenant, current_user)
