'''
    Pharmacy billing: the shop, how it invoices, and its branches and points
    of sale.

    The shop is the root of the model: every request resolves its shop from
    the owner of the token first (`shop_of`), and every query goes through
    it. Creating a shop also creates its head office (branch 0), the point of
    sale 0 of it and its invoicing settings, switched off: the shop can sell
    from the first moment.
'''
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from core.service_parameters import load_parameters
from models.billing import Branch, InvoiceSettings, PointOfSale, Shop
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
    ShopError,
    ShopIn,
    ShopOut
)

# The windows for returns and exchanges a shop chooses from; another is a
# development of its own.
RETURN_WINDOWS: list[str] = load_parameters({'BILLING_RETURN_WINDOW_HOURS': list})[
    'BILLING_RETURN_WINDOW_HOURS']

# The head office and its point of sale, as the SIN numbers them.
HEAD_OFFICE = 0
NO_SEPARATE_POINT = 0


def find_shop(
    db: Session,
    owner: str,
    lock: bool = False
) -> Shop | None:
    '''
        The shop of an owner, or None.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            lock (bool): Hold the row until the transaction ends — what
                taking the next number of a document needs.

        Returns:
            Shop | None: The shop.
    '''
    query = select(Shop).where(Shop.owner == owner)
    if lock:
        query = query.with_for_update()
    return db.execute(query).scalar_one_or_none()


def shop_of(
    db: Session,
    owner: str,
    lock: bool = False
) -> Shop:
    '''
        The shop of an owner, or SHOP_NOT_FOUND.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            lock (bool): Hold the row until the transaction ends.

        Returns:
            Shop: The shop.

        Raises:
            RegisterNotFoundError: The owner has not set up a shop yet.
    '''
    shop = find_shop(db, owner, lock)
    if shop is None:
        raise RegisterNotFoundError(detail = ShopError.SHOP_NOT_FOUND.value)
    return shop


def get_shop(
    db: Session,
    owner: str
) -> ShopOut:
    '''
        The shop's own data and parameters.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            ShopOut: The shop.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND.
    '''
    return _shop_out(shop_of(db, owner))


def save_shop(
    db: Session,
    owner: str,
    data: ShopIn,
    saved_by: str
) -> ShopOut:
    '''
        Creates the shop the first time — with its head office, its point of
        sale 0 and its invoicing switched off — or changes it after. The
        numbering is never touched: renaming a shop must not restart it.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (ShopIn): The shop as edited.
            saved_by (str): Who saves it.

        Returns:
            ShopOut: The shop as stored.

        Raises:
            InvalidInputError: Returns or exchanges on without one of the
                windows BearSoft offers.
    '''
    if (data.returns_enabled or data.exchanges_enabled) and \
            str(data.return_window_hours) not in RETURN_WINDOWS:
        raise InvalidInputError(detail = ShopError.RETURN_WINDOW_INVALID.value)
    shop = find_shop(db, owner)
    if shop is None:
        shop = Shop(owner = owner, **data.model_dump())
        shop.invoice_settings = InvoiceSettings()
        head_office = Branch(sin_code = HEAD_OFFICE, name = data.trade_name)
        head_office.points_of_sale.append(PointOfSale(sin_code = NO_SEPARATE_POINT))
        shop.branches.append(head_office)
        db.add(shop)
        message = f'Shop created for {owner} by {saved_by}.'
    else:
        for field, value in data.model_dump().items():
            setattr(shop, field, value)
        shop.updated_at, shop.updated_by = get_current_time_gmt(), saved_by
        message = f'Shop of {owner} updated by {saved_by}.'
    db.flush()
    logger.info(message)
    return _shop_out(shop)


def get_invoice_settings(
    db: Session,
    owner: str
) -> InvoiceSettingsOut:
    '''
        How the shop invoices.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            InvoiceSettingsOut: The invoicing settings.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND.
    '''
    return _invoice_settings_out(shop_of(db, owner).invoice_settings)


def save_invoice_settings(
    db: Session,
    owner: str,
    data: InvoiceSettingsIn,
    saved_by: str
) -> InvoiceSettingsOut:
    '''
        Changes how the shop invoices.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (InvoiceSettingsIn): The settings as edited.
            saved_by (str): Who saves them.

        Returns:
            InvoiceSettingsOut: The settings as stored.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND.
    '''
    settings = shop_of(db, owner).invoice_settings
    for field, value in data.model_dump().items():
        setattr(settings, field, value)
    settings.updated_at, settings.updated_by = get_current_time_gmt(), saved_by
    db.flush()
    message = f'Invoicing settings of {owner} updated by {saved_by}.'
    logger.info(message)
    return _invoice_settings_out(settings)


def list_branches(
    db: Session,
    owner: str
) -> BranchesResponse:
    '''
        The shop's branches with their points of sale, by SIN number.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            BranchesResponse: The branches.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND.
    '''
    branches = sorted(shop_of(db, owner).branches, key = lambda branch: branch.sin_code)
    items = [_branch_out(branch) for branch in branches]
    return BranchesResponse(items = items, total = len(items))


def create_branch(
    db: Session,
    owner: str,
    data: BranchIn
) -> BranchOut:
    '''
        Adds a branch, with its point of sale 0.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (BranchIn): The branch.

        Returns:
            BranchOut: The branch as stored.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND.
            RegisterAlreadyExistsError: The shop has a branch with that number.
    '''
    shop = shop_of(db, owner)
    if any(branch.sin_code == data.sin_code for branch in shop.branches):
        raise RegisterAlreadyExistsError(detail = ShopError.BRANCH_ALREADY_EXISTS.value)
    branch = Branch(**data.model_dump())
    branch.points_of_sale.append(PointOfSale(sin_code = NO_SEPARATE_POINT))
    shop.branches.append(branch)
    db.flush()
    message = f'Branch {data.sin_code} added to the shop of {owner}.'
    logger.info(message)
    return _branch_out(branch)


def update_branch(
    db: Session,
    owner: str,
    edit: BranchEdit
) -> BranchOut:
    '''
        Changes a branch; its SIN number stays.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            edit (BranchEdit): The branch and the fields to change.

        Returns:
            BranchOut: The branch as stored.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND or BRANCH_NOT_FOUND.
    '''
    branch = branch_of(shop_of(db, owner), edit.branch_id)
    for field, value in edit.model_dump(exclude_unset = True, exclude = {'branch_id'}).items():
        setattr(branch, field, value)
    db.flush()
    message = f'Branch {branch.sin_code} of {owner} updated.'
    logger.info(message)
    return _branch_out(branch)


def create_point_of_sale(
    db: Session,
    owner: str,
    data: PointOfSaleNew
) -> PointOfSaleOut:
    '''
        Adds a point of sale to a branch.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            data (PointOfSaleNew): The branch and the point of sale.

        Returns:
            PointOfSaleOut: The point of sale as stored.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND or BRANCH_NOT_FOUND.
            RegisterAlreadyExistsError: The branch has one with that number.
    '''
    branch = branch_of(shop_of(db, owner), data.branch_id)
    if any(point.sin_code == data.sin_code for point in branch.points_of_sale):
        raise RegisterAlreadyExistsError(detail = ShopError.POINT_OF_SALE_ALREADY_EXISTS.value)
    point = PointOfSale(sin_code = data.sin_code)
    branch.points_of_sale.append(point)
    db.flush()
    message = f'Point of sale {data.sin_code} added to branch {branch.sin_code} of {owner}.'
    logger.info(message)
    return _point_out(point)


def update_point_of_sale(
    db: Session,
    owner: str,
    edit: PointOfSaleEdit
) -> PointOfSaleOut:
    '''
        Puts a point of sale in or out of use; its SIN number stays.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            edit (PointOfSaleEdit): The point of sale and whether it is in use.

        Returns:
            PointOfSaleOut: The point of sale as stored.

        Raises:
            RegisterNotFoundError: SHOP_NOT_FOUND or POINT_OF_SALE_NOT_FOUND.
    '''
    point = next((point for branch in shop_of(db, owner).branches
                  for point in branch.points_of_sale if point.id == edit.point_id), None)
    if point is None:
        raise RegisterNotFoundError(detail = ShopError.POINT_OF_SALE_NOT_FOUND.value)
    point.is_active = edit.is_active
    db.flush()
    message = f'Point of sale {point.sin_code} of {owner} set active={edit.is_active}.'
    logger.info(message)
    return _point_out(point)


def working_point(shop: Shop) -> tuple[Branch, PointOfSale]:
    '''
        The branch and point of sale the shop sells from: the first active
        ones, by SIN number.

        Args:
            shop (Shop): The shop.

        Returns:
            tuple[Branch, PointOfSale]: The branch and its point of sale.

        Raises:
            RegisterNotFoundError: POINT_OF_SALE_NOT_FOUND when none is active.
    '''
    for branch in sorted(shop.branches, key = lambda branch: branch.sin_code):
        points = sorted((point for point in branch.points_of_sale if point.is_active),
                        key = lambda point: point.sin_code)
        if branch.is_active and points:
            return branch, points[0]
    raise RegisterNotFoundError(detail = ShopError.POINT_OF_SALE_NOT_FOUND.value)


def branch_of(
    shop: Shop,
    branch_id: int
) -> Branch:
    '''
        One branch of the shop, or BRANCH_NOT_FOUND: another shop's answers
        the same.

        Args:
            shop (Shop): The shop.
            branch_id (int): The branch.

        Returns:
            Branch: The branch.
    '''
    branch = next((branch for branch in shop.branches if branch.id == branch_id), None)
    if branch is None:
        raise RegisterNotFoundError(detail = ShopError.BRANCH_NOT_FOUND.value)
    return branch


def _shop_out(shop: Shop) -> ShopOut:
    '''
        A shop as the API returns it.

        Args:
            shop (Shop): The shop.

        Returns:
            ShopOut: With the numbers its next documents take.
    '''
    return ShopOut(
        **ShopIn.model_validate(shop, from_attributes = True).model_dump(),
        id = shop.id, created_at = shop.created_at, updated_at = shop.updated_at,
        next_sale_number = shop.last_sale_number + 1,
        next_purchase_number = shop.last_purchase_number + 1,
        next_order_number = shop.last_order_number + 1,
        next_expense_number = shop.last_expense_number + 1
    )


def _invoice_settings_out(settings: InvoiceSettings) -> InvoiceSettingsOut:
    '''
        The invoicing settings as the API returns them.

        Args:
            settings (InvoiceSettings): The settings.

        Returns:
            InvoiceSettingsOut: The settings.
    '''
    return InvoiceSettingsOut.model_validate(settings, from_attributes = True)


def _branch_out(branch: Branch) -> BranchOut:
    '''
        A branch as the API returns it.

        Args:
            branch (Branch): The branch.

        Returns:
            BranchOut: With its points of sale, by SIN number.
    '''
    points = sorted(branch.points_of_sale, key = lambda point: point.sin_code)
    return BranchOut(
        **BranchIn.model_validate(branch, from_attributes = True).model_dump(),
        id = branch.id, is_active = branch.is_active,
        points_of_sale = [_point_out(point) for point in points]
    )


def _point_out(point: PointOfSale) -> PointOfSaleOut:
    '''
        A point of sale as the API returns it.

        Args:
            point (PointOfSale): The point of sale.

        Returns:
            PointOfSaleOut: The point of sale.
    '''
    return PointOfSaleOut(id = point.id, branch_id = point.branch_id, sin_code = point.sin_code,
                          is_active = point.is_active, cuis_valid_until = point.cuis_valid_until)


def take_sale_number(
    db: Session,
    owner: str
) -> int:
    '''
        The next number of the shop's sale notes. The shop's row stays locked
        until the transaction ends: two tills never take the same number.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            int: The number taken, 1 the first time.
    '''
    shop = shop_of(db, owner, lock = True)
    shop.last_sale_number += 1
    db.flush()
    return shop.last_sale_number


def take_purchase_number(
    db: Session,
    owner: str
) -> int:
    '''
        The next number of the shop's purchase notes, locked as a sale's.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            int: The number taken, 1 the first time.
    '''
    shop = shop_of(db, owner, lock = True)
    shop.last_purchase_number += 1
    db.flush()
    return shop.last_purchase_number


def take_order_number(
    db: Session,
    owner: str
) -> int:
    '''
        The next number of the shop's purchase orders, locked as a sale's.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            int: The number taken, 1 the first time.
    '''
    shop = shop_of(db, owner, lock = True)
    shop.last_order_number += 1
    db.flush()
    return shop.last_order_number


def take_expense_number(
    db: Session,
    owner: str
) -> int:
    '''
        The next number of the shop's expense vouchers, locked as a sale's.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.

        Returns:
            int: The number taken, 1 the first time.
    '''
    shop = shop_of(db, owner, lock = True)
    shop.last_expense_number += 1
    db.flush()
    return shop.last_expense_number


def take_invoice_number(
    db: Session,
    owner: str,
    branch: int,
    point: int
) -> int:
    '''
        The next invoice number of a point of sale: the SIN numbers invoices
        per branch and point of sale. Its row stays locked until the
        transaction ends.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            branch (int): The branch, by its SIN number.
            point (int): The point of sale, by its SIN number.

        Returns:
            int: The number taken, 1 the first time.
    '''
    row = point_of_sale_at(db, owner, branch, point, lock = True)
    row.last_invoice_number += 1
    db.flush()
    return row.last_invoice_number


def take_credit_note_number(
    db: Session,
    owner: str,
    branch: int,
    point: int
) -> int:
    '''
        The next credit note number of a point of sale, locked as an invoice's.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            branch (int): The branch, by its SIN number.
            point (int): The point of sale, by its SIN number.

        Returns:
            int: The number taken, 1 the first time.
    '''
    row = point_of_sale_at(db, owner, branch, point, lock = True)
    row.last_credit_note_number += 1
    db.flush()
    return row.last_credit_note_number


def point_of_sale_at(
    db: Session,
    owner: str,
    branch: int,
    point: int,
    lock: bool = False
) -> PointOfSale:
    '''
        A point of sale of the shop by the SIN numbers of its branch and its
        own, or POINT_OF_SALE_NOT_FOUND.

        Args:
            db (Session): The database session.
            owner (str): The `client` of the token.
            branch (int): The branch, by its SIN number.
            point (int): The point of sale, by its SIN number.
            lock (bool): Hold the row until the transaction ends.

        Returns:
            PointOfSale: The point of sale.
    '''
    query = (select(PointOfSale).join(Branch).join(Shop).where(
        Shop.owner == owner, Branch.sin_code == branch, PointOfSale.sin_code == point))
    if lock:
        query = query.with_for_update()
    row = db.execute(query).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = ShopError.POINT_OF_SALE_NOT_FOUND.value)
    return row
