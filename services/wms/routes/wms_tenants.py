'''
    The companies of the partner's channel with their own portal and
    database, given from BearSoft's administration: only its administrators,
    and from its own portal, so these endpoints do not go through the check
    of the company's portal.
'''
from fastapi import APIRouter, Body, Depends, Request, status

from core.logger_config import custom_logger as logger
from core.security import get_current_user, require_roles
from controllers.wms_members import create_tenant_controller, list_tenants_controller
from schemas.wms import TenantIn, TenantOut, TenantsResponse

router = APIRouter(prefix = '/v1/wms', tags = ['WMS — Companies with their own database'])

ADMINS = ('ADMIN',)


@router.get('/tenants', response_model = TenantsResponse)
async def list_tenants_endpoint(
    request: Request,
    _: str = Depends(require_roles(*ADMINS)),
    current_user: str = Depends(get_current_user)
) -> TenantsResponse:
    ''' Endpoint for the companies with their own portal and database. '''
    return await list_tenants_controller(request = request, current_user = current_user)


@router.post('/tenants', response_model = TenantOut, status_code = status.HTTP_201_CREATED)
async def create_tenant_endpoint(
    request: Request,
    tenant: TenantIn = Body(...),
    _: str = Depends(require_roles(*ADMINS)),
    current_user: str = Depends(get_current_user)
) -> TenantOut:
    ''' Endpoint to give a company its own portal and database. '''
    message = f'{current_user} gives {tenant.client} the portal {tenant.subdomain}.'
    logger.info(message)
    return await create_tenant_controller(tenant = tenant, request = request,
                                          current_user = current_user)
