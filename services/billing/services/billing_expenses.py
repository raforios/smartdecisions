'''
    Pharmacy billing: the shop's expenses and their categories.

    An expense is money the shop paid, with its numbered voucher (boleta de
    egreso) and its type, the category the shop gave it. Nothing is paid
    without the payer's open till of today, whatever the method: cash is the
    default and leaves that till, which must hold it; by transfer, QR or card
    it leaves the drawer untouched. It is never deleted: a cancellation
    records who and when, and the expense stops counting — in its till, and
    in the account payable whose instalment it paid.

    The supplier debts (a purchase on the spot, an instalment of an account
    payable) are expenses too, and carry their type like any other.
'''
from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from core.exceptions import (
    InvalidInputError,
    RegisterAlreadyExistsError,
    RegisterNotFoundError
)
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.billing import PointOfSale, Shop
from models.billing_cash import Expense, ExpenseCategory, PayableInstallment
from models.billing_inventory import Purchase
from schemas.billing import BillingError, PaymentMethod
from schemas.billing_cash import (
    AccountStatus,
    CashSessionStatus,
    ExpenseCategoriesResponse,
    ExpenseCategoryIn,
    ExpenseCategoryOut,
    ExpenseError,
    ExpenseIn,
    ExpenseOut,
    ExpenseQuery,
    ExpensesResponse,
    MovementStatus
)
from services.billing import MONEY_DECIMALS
from services.billing_cash import Viewer, require_cash, require_sale_session
from services.billing_cash_sessions import expense_out, find_session
from services.billing_catalog import supplier_of
from services.billing_shop import shop_of, take_expense_number


@dataclass(frozen = True)
class ExpensePurpose:
    '''
        What an expense is about: its type, and the supplier debt it pays,
        if any.
    '''
    category: ExpenseCategory
    purchase: Purchase | None = None
    installment: PayableInstallment | None = None
    supplier_id: int | None = None


@dataclass(frozen = True)
class ExpenseDraft:
    '''
        An expense about to be written: what it pays, how and its receipt.
    '''
    payment_method: PaymentMethod
    amount: float
    purpose: ExpensePurpose
    document_number: str | None = None
    description: str | None = None


# --- categories ----------------------------------------------------------------

def list_categories(
    db: Session,
    owner: str
) -> ExpenseCategoriesResponse:
    '''
        The shop's categories of spending, by name.

        Args:
            db (Session): The database session.
            owner (str): The shop.

        Returns:
            ExpenseCategoriesResponse: Active and inactive ones.
    '''
    shop = shop_of(db, owner)
    rows = db.execute(select(ExpenseCategory).where(ExpenseCategory.shop_id == shop.id)
                      .order_by(ExpenseCategory.name)).scalars()
    return ExpenseCategoriesResponse(items = [_category_out(row) for row in rows])


def create_category(
    db: Session,
    owner: str,
    category: ExpenseCategoryIn
) -> ExpenseCategoryOut:
    '''
        Adds a category of spending to the shop.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            category (ExpenseCategoryIn): Its name.

        Returns:
            ExpenseCategoryOut: The category.

        Raises:
            RegisterAlreadyExistsError: The shop already has one by that name.
    '''
    shop = shop_of(db, owner)
    _check_name(db, shop, category.name.strip())
    row = ExpenseCategory(shop_id = shop.id, name = category.name.strip(),
                          is_active = category.is_active)
    db.add(row)
    db.flush()
    return _category_out(row)


def update_category(
    db: Session,
    owner: str,
    category_id: int,
    category: ExpenseCategoryIn
) -> ExpenseCategoryOut:
    '''
        Renames a category, or switches it off: the expenses already in it
        keep it, new ones cannot use it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            category_id (int): The category.
            category (ExpenseCategoryIn): Its name and whether it is active.

        Returns:
            ExpenseCategoryOut: The category.

        Raises:
            RegisterNotFoundError: No such category in this shop.
            RegisterAlreadyExistsError: Another one has that name.
    '''
    shop = shop_of(db, owner)
    row = _category(db, shop, category_id)
    _check_name(db, shop, category.name.strip(), row.id)
    row.name, row.is_active = category.name.strip(), category.is_active
    db.flush()
    return _category_out(row)


# --- expenses ------------------------------------------------------------------

def add_expense(
    db: Session,
    owner: str,
    paid_by: str,
    expense: ExpenseIn
) -> ExpenseOut:
    '''
        Records money the shop paid for something other than a supplier debt.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            paid_by (str): Who pays; in cash, from their open till.
            expense (ExpenseIn): What was paid, how and for what.

        Returns:
            ExpenseOut: The expense, with its voucher number.

        Raises:
            RegisterNotFoundError: No such category or supplier in this shop.
            InvalidInputError: An inactive category, a payment on credit, no
                open till or not enough cash in it.
    '''
    shop = shop_of(db, owner)
    category = active_category(db, shop, expense.category_id)
    if expense.supplier_id:
        supplier_of(db, shop, expense.supplier_id)
    row = pay_out(db, owner, paid_by, ExpenseDraft(
        payment_method = expense.payment_method, amount = expense.amount,
        purpose = ExpensePurpose(category = category, supplier_id = expense.supplier_id),
        document_number = expense.document_number, description = expense.description))
    return expense_out(row)


def pay_out(
    db: Session,
    owner: str,
    paid_by: str,
    draft: ExpenseDraft
) -> Expense:
    '''
        Writes one expense with the next voucher number, in the payer's open
        till of today; in cash it leaves that till, which must hold it.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            paid_by (str): Who pays.
            draft (ExpenseDraft): What it pays and how.

        Returns:
            Expense: The expense written.

        Raises:
            InvalidInputError: A payment on credit, no open till or not
                enough cash in it.
    '''
    if draft.payment_method is PaymentMethod.CREDIT:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_ON_CREDIT.value)
    shop = shop_of(db, owner)
    session_id = require_sale_session(db, owner, paid_by)
    if draft.payment_method is PaymentMethod.CASH:
        require_cash(db, owner, session_id, draft.amount)
    branch_id = db.get(PointOfSale, find_session(db, owner, session_id).point_of_sale_id
                       ).branch_id

    purpose = draft.purpose
    row = Expense(
        shop_id = shop.id, branch_id = branch_id, category = purpose.category,
        supplier_id = purpose.supplier_id, purchase = purpose.purchase,
        payable_installment = purpose.installment,
        cash_session_id = int(session_id),
        series = shop.expense_series, number = take_expense_number(db, owner),
        payment_method = draft.payment_method, amount = round(draft.amount, MONEY_DECIMALS),
        expense_date = get_current_time_gmt().date(), document_number = draft.document_number,
        description = draft.description, created_by = paid_by)
    db.add(row)
    db.flush()

    message = (f'Expense {row.series}-{row.number:06d} of {row.amount} paid by {paid_by} '
               f'for {owner} ({draft.payment_method.value}).')
    logger.info(message)
    return row


def cancel_expense(
    db: Session,
    owner: str,
    viewer: Viewer,
    expense_id: str
) -> ExpenseOut:
    '''
        Cancels an expense: it stays on record with who and when, and stops
        counting. Whoever paid it or a manager; one paid in cash, only while
        its till is open. The payment of an instalment leaves its account
        open again; a purchase paid on the spot keeps its expense, or it
        would stand unpaid and owing nothing.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            viewer (Viewer): Who cancels it.
            expense_id (str): The expense.

        Returns:
            ExpenseOut: The expense, cancelled.

        Raises:
            RegisterNotFoundError: No such expense in this shop.
            InvalidInputError: Already cancelled, a purchase's, somebody
                else's for a seller, or its till closed.
    '''
    row = _expense(db, owner, expense_id)
    if row.status is MovementStatus.CANCELLED:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_ALREADY_CANCELLED.value)
    if row.purchase_id:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_PAYS_PURCHASE.value)
    if not viewer.is_manager and row.created_by != viewer.email:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_NOT_YOURS.value)
    if row.cash_session_id and find_session(
            db, owner, str(row.cash_session_id)).status is not CashSessionStatus.OPEN:
        # What a closed till counted is frozen.
        raise InvalidInputError(detail = BillingError.CASH_SESSION_CLOSED.value)
    row.status = MovementStatus.CANCELLED
    row.cancelled_by, row.cancelled_at = viewer.email, get_current_time_gmt()
    if row.payable_installment:
        # Something is owed again, whatever was paid before.
        row.payable_installment.payable.status = AccountStatus.OPEN
    db.flush()

    message = f'Expense {row.series}-{row.number:06d} of {owner} cancelled by {viewer.email}.'
    logger.info(message)
    return expense_out(row)


def get_expense(
    db: Session,
    owner: str,
    expense_id: str
) -> ExpenseOut:
    '''
        One expense of the shop.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            expense_id (str): The expense.

        Returns:
            ExpenseOut: The expense.

        Raises:
            RegisterNotFoundError: No such expense in this shop.
    '''
    return expense_out(_expense(db, owner, expense_id))


def list_expenses(
    db: Session,
    owner: str,
    query: ExpenseQuery
) -> ExpensesResponse:
    '''
        The shop's expenses, newest first.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            query (ExpenseQuery): Days, category and status to narrow to.

        Returns:
            ExpensesResponse: The expenses and what the active ones add up to.
    '''
    rows = _of_shop(owner).order_by(Expense.id.desc())
    if query.date_from:
        rows = rows.where(Expense.expense_date >= query.date_from)
    if query.date_to:
        rows = rows.where(Expense.expense_date <= query.date_to)
    if query.category_id:
        rows = rows.where(Expense.expense_category_id == query.category_id)
    if query.status:
        rows = rows.where(Expense.status == query.status)
    items = [expense_out(row) for row in db.execute(rows).scalars()]
    return ExpensesResponse(
        items = items, total = len(items),
        amount = round(sum(item.amount for item in items
                           if item.status is MovementStatus.ACTIVE), MONEY_DECIMALS))


# --- helpers -------------------------------------------------------------------

def _of_shop(owner: str) -> Select:
    '''
        The expenses of one shop: the owner is part of the query.

        Args:
            owner (str): The shop.

        Returns:
            Select: The query, to narrow further.
    '''
    return select(Expense).join(Shop, Expense.shop_id == Shop.id).where(Shop.owner == owner)


def _expense(
    db: Session,
    owner: str,
    expense_id: str
) -> Expense:
    '''
        One expense of the shop, or EXPENSE_NOT_FOUND: another shop's answers
        the same.

        Args:
            db (Session): The database session.
            owner (str): The shop.
            expense_id (str): The expense, as the API names it.

        Returns:
            Expense: The expense.
    '''
    row = None
    if str(expense_id).isdigit():
        row = db.execute(_of_shop(owner).where(Expense.id == int(expense_id))
                         ).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = BillingError.EXPENSE_NOT_FOUND.value)
    return row


def active_category(
    db: Session,
    shop: Shop,
    category_id: int | None
) -> ExpenseCategory:
    '''
        The type a new expense takes: a category of the shop still in use.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            category_id (int | None): The category; none is refused.

        Returns:
            ExpenseCategory: The category.

        Raises:
            InvalidInputError: EXPENSE_CATEGORY_REQUIRED or EXPENSE_CATEGORY_INACTIVE.
            RegisterNotFoundError: EXPENSE_CATEGORY_NOT_FOUND.
    '''
    if category_id is None:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_CATEGORY_REQUIRED.value)
    category = _category(db, shop, category_id)
    if not category.is_active:
        raise InvalidInputError(detail = ExpenseError.EXPENSE_CATEGORY_INACTIVE.value)
    return category


def _category(
    db: Session,
    shop: Shop,
    category_id: int
) -> ExpenseCategory:
    '''
        One category of the shop, or EXPENSE_CATEGORY_NOT_FOUND.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            category_id (int): The category.

        Returns:
            ExpenseCategory: The category.
    '''
    row = db.execute(select(ExpenseCategory).where(
        ExpenseCategory.shop_id == shop.id, ExpenseCategory.id == category_id)
    ).scalar_one_or_none()
    if row is None:
        raise RegisterNotFoundError(detail = ExpenseError.EXPENSE_CATEGORY_NOT_FOUND.value)
    return row


def _check_name(
    db: Session,
    shop: Shop,
    name: str,
    category_id: int | None = None
) -> None:
    '''
        Refuses a category name the shop already uses for another one.

        Args:
            db (Session): The database session.
            shop (Shop): The shop.
            name (str): The name.
            category_id (int | None): The category being renamed, if any.

        Raises:
            RegisterAlreadyExistsError: EXPENSE_CATEGORY_EXISTS.
    '''
    taken = db.execute(select(ExpenseCategory.id).where(
        ExpenseCategory.shop_id == shop.id, ExpenseCategory.name == name,
        ExpenseCategory.id != (category_id or 0))).first()
    if taken:
        raise RegisterAlreadyExistsError(detail = ExpenseError.EXPENSE_CATEGORY_EXISTS.value)


def _category_out(row: ExpenseCategory) -> ExpenseCategoryOut:
    '''
        A category as the API returns it.

        Args:
            row (ExpenseCategory): The category.

        Returns:
            ExpenseCategoryOut: The category.
    '''
    return ExpenseCategoryOut(category_id = row.id, name = row.name, is_active = row.is_active)
