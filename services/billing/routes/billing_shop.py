'''
    The shop, how it invoices, and its branches and points of sale: HTTP
    layer.

    Anybody of the shop reads them; only whoever runs the shop changes them.
    The owner is the shop the token names, never a parameter.
'''
from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Request

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import get_current_owner, get_current_user, require_roles
from controllers.billing_shop import (
    create_branch_controller,
    create_point_of_sale_controller,
    get_invoice_settings_controller,
    get_shop_controller,
    list_branches_controller,
    save_invoice_settings_controller,
    save_shop_controller,
    update_branch_controller,
    update_point_of_sale_controller
)
from schemas.billing_shop import (
    BranchEdit,
    BranchIn,
    BranchOut,
    BranchPatch,
    BranchesResponse,
    InvoiceSettingsIn,
    InvoiceSettingsOut,
    PointOfSaleEdit,
    PointOfSaleIn,
    PointOfSaleNew,
    PointOfSaleOut,
    PointOfSalePatch,
    ShopIn,
    ShopOut
)

router = APIRouter(prefix = '/v1/billing', tags = ['Billing — Shop'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')


def branch_edit(
    patch: BranchPatch = Body(...),
    branch_id: int = Path(..., ge = 1)
) -> BranchEdit:
    '''
        Which branch changes and how.

        Args:
            patch (BranchPatch): The fields to change.
            branch_id (int): The branch.

        Returns:
            BranchEdit: The edit the controller receives.
    '''
    return BranchEdit(branch_id = branch_id, **patch.model_dump(exclude_unset = True))


def new_point_of_sale(
    point: PointOfSaleIn = Body(...),
    branch_id: int = Path(..., ge = 1)
) -> PointOfSaleNew:
    '''
        The point of sale and the branch it goes in.

        Args:
            point (PointOfSaleIn): The point of sale.
            branch_id (int): The branch.

        Returns:
            PointOfSaleNew: What the controller receives.
    '''
    return PointOfSaleNew(branch_id = branch_id, **point.model_dump())


def point_of_sale_edit(
    patch: PointOfSalePatch = Body(...),
    point_id: int = Path(..., ge = 1)
) -> PointOfSaleEdit:
    '''
        Which point of sale changes and how.

        Args:
            patch (PointOfSalePatch): Whether it is in use.
            point_id (int): The point of sale.

        Returns:
            PointOfSaleEdit: The edit the controller receives.
    '''
    return PointOfSaleEdit(point_id = point_id, **patch.model_dump())


@router.get('/shop', response_model = ShopOut)
async def get_shop_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ShopOut:
    ''' Endpoint for the shop's own data and parameters. '''
    return await get_shop_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.put('/shop', response_model = ShopOut)
async def save_shop_endpoint(
    request: Request,
    shop: ShopIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ShopOut:
    ''' Endpoint to create the shop the first time, or to change it. '''
    message = f'Shop {owner}: {current_user} saves the shop.'
    logger.info(message)
    return await save_shop_controller(
        db = db, owner = owner, shop = shop,
        request = request, current_user = current_user
    )


@router.get('/shop/invoicing', response_model = InvoiceSettingsOut)
async def get_invoice_settings_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> InvoiceSettingsOut:
    ''' Endpoint for how the shop invoices. '''
    return await get_invoice_settings_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.put('/shop/invoicing', response_model = InvoiceSettingsOut)
async def save_invoice_settings_endpoint(
    request: Request,
    settings: InvoiceSettingsIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> InvoiceSettingsOut:
    ''' Endpoint to change how the shop invoices. '''
    message = f'Shop {owner}: {current_user} saves the invoicing settings.'
    logger.info(message)
    return await save_invoice_settings_controller(
        db = db, owner = owner, settings = settings,
        request = request, current_user = current_user
    )


@router.get('/branches', response_model = BranchesResponse)
async def list_branches_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> BranchesResponse:
    ''' Endpoint for the shop's branches with their points of sale. '''
    return await list_branches_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.post('/branches', response_model = BranchOut)
async def create_branch_endpoint(
    request: Request,
    branch: BranchIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> BranchOut:
    ''' Endpoint to add a branch. '''
    message = f'Shop {owner}: {current_user} adds branch {branch.sin_code}.'
    logger.info(message)
    return await create_branch_controller(
        db = db, owner = owner, branch = branch,
        request = request, current_user = current_user
    )


@router.patch('/branches/{branch_id}', response_model = BranchOut)
async def update_branch_endpoint(
    request: Request,
    edit: BranchEdit = Depends(branch_edit),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> BranchOut:
    ''' Endpoint to change a branch. '''
    message = f'Shop {owner}: {current_user} changes branch {edit.branch_id}.'
    logger.info(message)
    return await update_branch_controller(
        db = db, owner = owner, edit = edit,
        request = request, current_user = current_user
    )


@router.post('/branches/{branch_id}/points-of-sale', response_model = PointOfSaleOut)
async def create_point_of_sale_endpoint(
    request: Request,
    point: PointOfSaleNew = Depends(new_point_of_sale),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PointOfSaleOut:
    ''' Endpoint to add a point of sale to a branch. '''
    message = f'Shop {owner}: {current_user} adds a point of sale to branch {point.branch_id}.'
    logger.info(message)
    return await create_point_of_sale_controller(
        db = db, owner = owner, point = point,
        request = request, current_user = current_user
    )


@router.patch('/points-of-sale/{point_id}', response_model = PointOfSaleOut)
async def update_point_of_sale_endpoint(
    request: Request,
    edit: PointOfSaleEdit = Depends(point_of_sale_edit),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> PointOfSaleOut:
    ''' Endpoint to put a point of sale in or out of use. '''
    message = f'Shop {owner}: {current_user} changes point of sale {edit.point_id}.'
    logger.info(message)
    return await update_point_of_sale_controller(
        db = db, owner = owner, edit = edit,
        request = request, current_user = current_user
    )
