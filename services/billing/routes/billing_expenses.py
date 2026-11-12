'''
    The shop's expenses and their categories: HTTP layer.

    Anybody at the counter pays an expense (in cash, from their own open
    till) and cancels their own; whoever runs the shop reads them all,
    cancels any and sets up the categories. The owner is the shop the token
    names and the payer is the token's e-mail: neither is a parameter.
'''
from datetime import date as date_type
from typing import Any

from sqlalchemy.orm import Session
from fastapi import APIRouter, Body, Depends, Path, Query, Request, status

from core.db_connection import GET_DB_TRANSACTION
from core.logger_config import custom_logger as logger
from core.security import (
    get_current_owner,
    get_current_payload,
    get_current_user,
    require_roles
)
from controllers.billing_expenses import (
    add_expense_controller,
    cancel_expense_controller,
    create_expense_category_controller,
    get_expense_controller,
    list_expense_categories_controller,
    list_expenses_controller,
    update_expense_category_controller
)
from schemas.billing_cash import (
    ExpenseCategoriesResponse,
    ExpenseCategoryIn,
    ExpenseCategoryOut,
    ExpenseIn,
    ExpenseOut,
    ExpenseQuery,
    ExpensesResponse,
    MovementStatus
)

router = APIRouter(prefix = '/v1/billing', tags = ['Billing — Expenses'])

# Same pair that runs the shop in `routes/billing.py`.
MANAGERS = ('ADMIN', 'MANAGER')

EXPENSE_ID = Path(..., min_length = 1, max_length = 20, description = 'The expense.')


def expense_query(
    date_from: date_type | None = Query(None, description = 'First day.'),
    date_to: date_type | None = Query(None, description = 'Last day.'),
    category_id: int | None = Query(None, ge = 1),
    expense_status: MovementStatus | None = Query(None, alias = 'status')
) -> ExpenseQuery:
    '''
        The filters of an expense list, as one argument.

        Returns:
            ExpenseQuery: What to narrow to.
    '''
    return ExpenseQuery(date_from = date_from, date_to = date_to,
                        category_id = category_id, status = expense_status)


def category_target(
    category_id: int = Path(..., ge = 1),
    category: ExpenseCategoryIn = Body(...)
) -> tuple[int, ExpenseCategoryIn]:
    '''
        Which category changes and how.

        Returns:
            tuple[int, ExpenseCategoryIn]: What the controller receives.
    '''
    return category_id, category


def cancel_target(
    expense_id: str = EXPENSE_ID,
    payload: dict[str, Any] = Depends(get_current_payload)
) -> tuple[str, bool]:
    '''
        The expense to cancel and whether the caller runs the shop.

        Returns:
            tuple[str, bool]: The expense and the caller's reach.
    '''
    return expense_id, payload.get('role') in MANAGERS


@router.get('/expense-categories', response_model = ExpenseCategoriesResponse)
async def list_expense_categories_endpoint(
    request: Request,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ExpenseCategoriesResponse:
    ''' Endpoint for the shop's categories of spending. '''
    return await list_expense_categories_controller(
        db = db, owner = owner,
        request = request, current_user = current_user
    )


@router.post('/expense-categories', response_model = ExpenseCategoryOut,
             status_code = status.HTTP_201_CREATED)
async def create_expense_category_endpoint(
    request: Request,
    category: ExpenseCategoryIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ExpenseCategoryOut:
    ''' Endpoint to add a category of spending. '''
    message = f'{current_user} adds expense category {category.name} to {owner}.'
    logger.info(message)
    return await create_expense_category_controller(
        db = db, owner = owner, category = category,
        request = request, current_user = current_user
    )


@router.put('/expense-categories/{category_id}', response_model = ExpenseCategoryOut)
async def update_expense_category_endpoint(
    request: Request,
    target: tuple[int, ExpenseCategoryIn] = Depends(category_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ExpenseCategoryOut:
    ''' Endpoint to rename a category or switch it off. '''
    message = f'{current_user} changes expense category {target[0]} of {owner}.'
    logger.info(message)
    return await update_expense_category_controller(
        db = db, owner = owner, target = target,
        request = request, current_user = current_user
    )


@router.post('/expenses', response_model = ExpenseOut, status_code = status.HTTP_201_CREATED)
async def add_expense_endpoint(
    request: Request,
    expense: ExpenseIn,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ExpenseOut:
    ''' Endpoint to record money the shop paid. '''
    message = f'{current_user} pays {expense.amount} for {owner}.'
    logger.info(message)
    return await add_expense_controller(
        db = db, owner = owner, expense = expense,
        request = request, current_user = current_user
    )


@router.get('/expenses', response_model = ExpensesResponse)
async def list_expenses_endpoint(
    request: Request,
    query: ExpenseQuery = Depends(expense_query),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ExpensesResponse:
    ''' Endpoint for the shop's expenses. '''
    return await list_expenses_controller(
        db = db, owner = owner, query = query,
        request = request, current_user = current_user
    )


@router.get('/expenses/{expense_id}', response_model = ExpenseOut)
async def get_expense_endpoint(
    request: Request,
    expense_id: str = EXPENSE_ID,
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(require_roles(*MANAGERS)),
    current_user: str = Depends(get_current_user)
) -> ExpenseOut:
    ''' Endpoint for one expense. '''
    return await get_expense_controller(
        db = db, owner = owner, expense_id = expense_id,
        request = request, current_user = current_user
    )


@router.post('/expenses/{expense_id}/cancel', response_model = ExpenseOut)
async def cancel_expense_endpoint(
    request: Request,
    target: tuple[str, bool] = Depends(cancel_target),
    db: Session = Depends(GET_DB_TRANSACTION, scope = 'function'),
    owner: str = Depends(get_current_owner),
    current_user: str = Depends(get_current_user)
) -> ExpenseOut:
    ''' Endpoint to cancel an expense. '''
    message = f'{current_user} cancels expense {target[0]} of {owner}.'
    logger.info(message)
    return await cancel_expense_controller(
        db = db, owner = owner, target = target,
        request = request, current_user = current_user
    )
