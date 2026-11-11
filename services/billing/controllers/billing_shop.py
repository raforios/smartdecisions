'''
    The shop, how it invoices, and its branches and points of sale:
    orchestration between the HTTP layer and the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and every one that changes something carries
    `@audit_event`.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_shop import (
    BranchEdit,
    BranchIn,
    BranchOut,
    BranchesResponse,
    InvoiceSettingsIn,
    InvoiceSettingsOut,
    PointOfSaleEdit,
    PointOfSaleNew,
    PointOfSaleOut,
    ShopIn,
    ShopOut
)
from services import billing_shop

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def get_shop_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ShopOut:
    '''
        The shop's own data and parameters.
    '''
    return billing_shop.get_shop(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Shop', 'UPSERT')
async def save_shop_controller(
    db: Session,
    owner: str,
    shop: ShopIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ShopOut:
    '''
        Creates the shop the first time, or changes it.
    '''
    return billing_shop.save_shop(db, owner, shop, current_user)


@handle_service_errors(SERVICE)
async def get_invoice_settings_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> InvoiceSettingsOut:
    '''
        How the shop invoices.
    '''
    return billing_shop.get_invoice_settings(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'InvoiceSettings', 'UPDATE')
async def save_invoice_settings_controller(
    db: Session,
    owner: str,
    settings: InvoiceSettingsIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> InvoiceSettingsOut:
    '''
        Changes how the shop invoices.
    '''
    return billing_shop.save_invoice_settings(db, owner, settings, current_user)


@handle_service_errors(SERVICE)
async def list_branches_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> BranchesResponse:
    '''
        The shop's branches with their points of sale.
    '''
    return billing_shop.list_branches(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Branch', 'CREATE')
async def create_branch_controller(
    db: Session,
    owner: str,
    branch: BranchIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> BranchOut:
    '''
        Adds a branch, with its point of sale 0.
    '''
    return billing_shop.create_branch(db, owner, branch)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Branch', 'UPDATE')
async def update_branch_controller(
    db: Session,
    owner: str,
    edit: BranchEdit,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> BranchOut:
    '''
        Changes a branch.
    '''
    return billing_shop.update_branch(db, owner, edit)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PointOfSale', 'CREATE')
async def create_point_of_sale_controller(
    db: Session,
    owner: str,
    point: PointOfSaleNew,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PointOfSaleOut:
    '''
        Adds a point of sale to a branch.
    '''
    return billing_shop.create_point_of_sale(db, owner, point)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'PointOfSale', 'UPDATE')
async def update_point_of_sale_controller(
    db: Session,
    owner: str,
    edit: PointOfSaleEdit,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> PointOfSaleOut:
    '''
        Puts a point of sale in or out of use.
    '''
    return billing_shop.update_point_of_sale(db, owner, edit)
