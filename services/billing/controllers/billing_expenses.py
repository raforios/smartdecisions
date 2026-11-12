'''
    The shop's expenses and their categories: orchestration between the HTTP
    layer and the services.

    Same contract as `controllers/billing.py`: every controller carries
    `@handle_service_errors`, and every one that changes something carries
    `@audit_event`, so who paid, cancelled or set up a category is on record.
'''
from sqlalchemy.orm import Session
from fastapi import Request

from core.utils import audit_event, handle_service_errors
from schemas.billing_cash import (
    ExpenseCategoriesResponse,
    ExpenseCategoryIn,
    ExpenseCategoryOut,
    ExpenseIn,
    ExpenseOut,
    ExpenseQuery,
    ExpensesResponse
)
from services import billing_expenses
from services.billing_cash import Viewer

SERVICE = 'BILLING'


@handle_service_errors(SERVICE)
async def list_expense_categories_controller(
    db: Session,
    owner: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpenseCategoriesResponse:
    '''
        The shop's categories of spending.
    '''
    return billing_expenses.list_categories(db, owner)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ExpenseCategory', 'CREATE', id_field = 'category_id')
async def create_expense_category_controller(
    db: Session,
    owner: str,
    category: ExpenseCategoryIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpenseCategoryOut:
    '''
        Adds a category of spending.
    '''
    return billing_expenses.create_category(db, owner, category)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'ExpenseCategory', 'UPDATE', id_field = 'category_id')
async def update_expense_category_controller(
    db: Session,
    owner: str,
    target: tuple[int, ExpenseCategoryIn],
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpenseCategoryOut:
    '''
        Renames a category or switches it off.
    '''
    category_id, category = target
    return billing_expenses.update_category(db, owner, category_id, category)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Expense', 'CREATE', id_field = 'expense_id')
async def add_expense_controller(
    db: Session,
    owner: str,
    expense: ExpenseIn,
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ExpenseOut:
    '''
        Records money the shop paid; in cash, from the caller's open till.
    '''
    return billing_expenses.add_expense(db, owner, current_user, expense)


@handle_service_errors(SERVICE)
async def list_expenses_controller(
    db: Session,
    owner: str,
    query: ExpenseQuery,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpensesResponse:
    '''
        The shop's expenses, newest first.
    '''
    return billing_expenses.list_expenses(db, owner, query)


@handle_service_errors(SERVICE)
async def get_expense_controller(
    db: Session,
    owner: str,
    expense_id: str,
    request: Request, # pylint: disable=unused-argument
    current_user: str # pylint: disable=unused-argument
) -> ExpenseOut:
    '''
        One expense.
    '''
    return billing_expenses.get_expense(db, owner, expense_id)


@handle_service_errors(SERVICE)
@audit_event(SERVICE, 'Expense', 'CANCEL', id_field = 'expense_id')
async def cancel_expense_controller(
    db: Session,
    owner: str,
    target: tuple[str, bool],
    request: Request, # pylint: disable=unused-argument
    current_user: str
) -> ExpenseOut:
    '''
        Cancels an expense: whoever paid it or a manager.
    '''
    expense_id, is_manager = target
    return billing_expenses.cancel_expense(db, owner, Viewer(current_user, is_manager),
                                           expense_id)
