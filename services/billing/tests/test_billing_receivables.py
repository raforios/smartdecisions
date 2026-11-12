'''
    Sales on credit and their collections.

    What they protect: the part on credit opens an account with its plan, and
    a plan that is missing, out of order, in the past or not adding up is
    refused before any stock moves; a collection enters the collector's till
    and pays the account, never more than an instalment owes; a cancelled
    collection stops counting; a sale with collections is not cancelled; and
    a customer's accounts are their statement.
'''
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest

from core import utils
from core.exceptions import InvalidInputError, RegisterNotFoundError
from core.utils import get_current_time_gmt
from controllers import billing_receivables as controllers
from schemas.billing import (
    Buyer,
    InstallmentIn,
    Payment,
    PaymentMethod,
    PurchaseLineIn,
    SaleLineIn,
    SaleNoteIn
)
from schemas.billing_cash import AccountStatus
from schemas.billing_receivables import (
    CollectionIn,
    ReceivableError,
    ReceivableOut,
    ReceivablesResponse
)
from services import (
    billing_bridge,
    billing_cash,
    billing_receivables,
    billing_sales,
    billing_stock
)
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _receive,
    _register
)
from tests.test_billing_returns import ( # pylint: disable=unused-import
    _adjustments,
    _cancel,
    _cancellations,
    _return
)
from tests.test_billing_sale_invoice import _invoicing_shop, _sent # pylint: disable=unused-import

BUYER = Buyer(name = 'Ana Quispe', document = '4567890', document_type = 1)
CASH, CREDIT = PaymentMethod.CASH, PaymentMethod.CREDIT


def _days(count: int):
    '''A day counted from today.'''
    return get_current_time_gmt().date() + timedelta(days = count)


def _note(
    plan,
    buyer = BUYER
) -> SaleNoteIn:
    '''Two units at Bs 6: Bs 2 now, Bs 10 on credit, with the given plan.'''
    return SaleNoteIn(lines = [SaleLineIn(sku = 'PARA500', quantity = 2)], buyer = buyer,
                      payments = [Payment(method = CASH, amount = 2.0),
                                  Payment(method = CREDIT, amount = 10.0)],
                      installments = plan)


PLAN = [InstallmentIn(due_date = _days(15), amount = 4.0),
        InstallmentIn(due_date = _days(45), amount = 6.0)]


def _stocked(db) -> None:
    '''Ten units of the product, bought at 3, sold at 6.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                 sale_price = 6.0, expiry_date = LATER)])


def _credit_sale(db):
    '''A sale with Bs 10 on credit in two instalments.'''
    _stocked(db)
    return billing_sales.issue_sale(db, OWNER, _note(PLAN), CASHIER)


def test_the_part_on_credit_opens_an_account_with_its_plan(db):
    '''The account owes what was financed, instalment by instalment.'''
    sale = _credit_sale(db)
    account = billing_receivables.get_receivable(db, OWNER, sale.receivable_id)
    assert (account.status, account.financed, account.balance) == (AccountStatus.OPEN, 10.0, 10.0)
    assert [(part.number, part.amount, part.overdue) for part in account.installments] == \
        [(1, 4.0, False), (2, 6.0, False)]
    assert account.customer_document == BUYER.document


@pytest.mark.parametrize(('note', 'error'), [
    (_note(None), ReceivableError.CREDIT_NEEDS_INSTALLMENTS),
    (_note(PLAN, buyer = Buyer()), ReceivableError.CREDIT_NEEDS_CUSTOMER),
    (_note(PLAN[::-1]), ReceivableError.INSTALLMENTS_OUT_OF_ORDER),
    (_note([InstallmentIn(due_date = _days(-1), amount = 10.0)]),
     ReceivableError.INSTALLMENT_DUE_IN_THE_PAST),
    (_note(PLAN[:1]), ReceivableError.INSTALLMENTS_DO_NOT_ADD_UP),
    (SaleNoteIn(lines = [SaleLineIn(sku = 'PARA500', quantity = 2)], installments = PLAN),
     ReceivableError.INSTALLMENTS_WITHOUT_CREDIT)
])
def test_a_wrong_plan_is_refused_before_stock_moves(
    db,
    note,
    error
):
    '''Each reason by its code; the shelf keeps its ten units.'''
    _stocked(db)
    with pytest.raises(InvalidInputError) as refused:
        billing_sales.issue_sale(db, OWNER, note, CASHIER)
    assert refused.value.detail == error.value
    assert billing_stock.get_product(db, OWNER, 'PARA500').available_quantity == 10


def test_a_collection_enters_the_till_and_pays_the_account(db):
    '''Cash collected counts in the till; collected in full, the account is paid.'''
    sale = _credit_sale(db)
    before = billing_cash.current_session(db, OWNER, CASHIER).expected_cash
    billing_receivables.collect(db, OWNER, sale.receivable_id,
                                CollectionIn(installment_number = 1, amount = 4.0), CASHIER)
    till = billing_cash.current_session(db, OWNER, CASHIER)
    assert till.expected_cash == before + 4.0
    assert (till.collections_total, till.income_total) == (4.0, 2.0)
    paid = billing_receivables.collect(
        db, OWNER, sale.receivable_id,
        CollectionIn(installment_number = 2, amount = 6.0,
                     payment_method = PaymentMethod.BANK_TRANSFER), CASHIER)
    assert (paid.status, paid.balance) == (AccountStatus.PAID, 0.0)


@pytest.mark.parametrize(('collection', 'error'), [
    (CollectionIn(installment_number = 1, amount = 4.5),
     ReceivableError.COLLECTION_EXCEEDS_BALANCE),
    (CollectionIn(installment_number = 1, amount = 1.0, payment_method = CREDIT),
     ReceivableError.COLLECTION_ON_CREDIT)
])
def test_a_collection_never_takes_more_than_owed_nor_on_credit(
    db,
    collection,
    error
):
    '''An instalment of Bs 4 takes no 4.5, and credit pays nothing.'''
    sale = _credit_sale(db)
    with pytest.raises(InvalidInputError) as refused:
        billing_receivables.collect(db, OWNER, sale.receivable_id, collection, CASHIER)
    assert refused.value.detail == error.value


def test_a_cancelled_collection_stops_counting_and_only_its_collector_cancels_it(db):
    '''Another user's cancellation answers as if it did not exist.'''
    sale = _credit_sale(db)
    account = billing_receivables.collect(db, OWNER, sale.receivable_id,
                                          CollectionIn(installment_number = 1, amount = 4.0),
                                          CASHIER)
    collection_id = account.collections[0].collection_id
    with pytest.raises(RegisterNotFoundError):
        billing_receivables.cancel_collection(db, OWNER, collection_id, 'otra@farmacia.bo')
    again = billing_receivables.cancel_collection(db, OWNER, collection_id, CASHIER)
    assert (again.balance, again.collections[0].status.value) == (10.0, 'CANCELLED')


def test_a_sale_with_collections_is_not_cancelled_and_without_them_its_account_is(db):
    '''First the collections are cancelled; then the sale takes its account along.'''
    sale = _credit_sale(db)
    account = billing_receivables.collect(db, OWNER, sale.receivable_id,
                                          CollectionIn(installment_number = 1, amount = 4.0),
                                          CASHIER)
    with pytest.raises(InvalidInputError) as refused:
        billing_sales.cancel_sale(db, OWNER, sale.sale_id, CASHIER)
    assert refused.value.detail == ReceivableError.SALE_HAS_COLLECTIONS.value
    billing_receivables.cancel_collection(db, OWNER, account.collections[0].collection_id,
                                          CASHIER)
    billing_sales.cancel_sale(db, OWNER, sale.sale_id, CASHIER)
    assert billing_receivables.get_receivable(db, OWNER, sale.receivable_id).status is \
        AccountStatus.CANCELLED


def test_a_customers_accounts_are_their_statement(db):
    '''Filtered by NIT or CI, with what they still owe.'''
    sale = _credit_sale(db)
    statement = billing_receivables.list_receivables(db, OWNER, BUYER.document)
    assert ([item.receivable_id for item in statement.items], statement.balance) == \
        ([sale.receivable_id], 10.0)
    assert billing_receivables.list_receivables(db, OWNER, '999').total == 0
    assert billing_receivables.list_receivables(db, OWNER, status = AccountStatus.PAID).total == 0


def test_a_sale_on_credit_reaches_smartdecisions_as_credit(db):
    '''The terms say credit; the method, what was paid at once.'''
    row = billing_bridge.sale_rows(_credit_sale(db))[0]
    assert (row['payment_terms'], row['payment_method']) == ('CREDIT', 'CASH')


def test_the_receivable_controllers_return_their_models(db):
    '''Each endpoint returns its model; collecting and cancelling are audited.'''
    sale = _credit_sale(db)
    audited = []

    def _record(
        result, # pylint: disable=unused-argument
        kwargs, # pylint: disable=unused-argument
        spec
    ):
        audited.append((spec.entity_name, spec.action))
        return {}

    common = {'db': db, 'owner': OWNER, 'request': None, 'current_user': CASHIER}
    with patch.object(utils, '_audit_payload', _record), \
            patch.object(utils, 'send_audit_event', AsyncMock()):
        listed = asyncio.run(controllers.list_receivables_controller(
            filters = (None, None), **common))
        one = asyncio.run(controllers.get_receivable_controller(
            receivable_id = sale.receivable_id, **common))
        collected = asyncio.run(controllers.collect_controller(
            target = (sale.receivable_id, CollectionIn(installment_number = 1, amount = 1.0)),
            **common))
        cancelled = asyncio.run(controllers.cancel_collection_controller(
            collection_id = collected.collections[0].collection_id, **common))

    assert isinstance(listed, ReceivablesResponse)
    assert isinstance(one, ReceivableOut)
    assert cancelled.balance == 10.0
    assert audited == [('Receivable', 'COLLECT'), ('Receivable', 'CANCEL_COLLECTION')]


def _invoiced_credit_sale(db):
    '''Two units at Bs 100, invoiced: Bs 50 in cash, Bs 150 in two instalments of 75.'''
    _invoicing_shop(db)
    return billing_sales.issue_sale(db, OWNER, SaleNoteIn(
        lines = [SaleLineIn(sku = 'CONS1', quantity = 2)], buyer = BUYER,
        payments = [Payment(method = CASH, amount = 50.0),
                    Payment(method = CREDIT, amount = 150.0)],
        installments = [InstallmentIn(due_date = _days(15), amount = 75.0),
                        InstallmentIn(due_date = _days(45), amount = 75.0)]), CASHIER)


def test_a_return_takes_off_the_debt_first_from_the_last_instalment(
    db,
    sent, # pylint: disable=unused-argument
    adjustments, # pylint: disable=unused-argument
    cancellations # pylint: disable=unused-argument
):
    '''Bs 120 still owed: a return of 100 leaves the till alone and owes 20;
    cancelling the note gives the debt back.'''
    sale = _invoiced_credit_sale(db)
    billing_receivables.collect(db, OWNER, sale.receivable_id,
                                CollectionIn(installment_number = 1, amount = 30.0), CASHIER)
    note = _return(db, sale.sale_id)
    assert [(refund.method, refund.amount) for refund in note.refunds] == [(CREDIT, 100.0)]
    account = billing_receivables.get_receivable(db, OWNER, sale.receivable_id)
    assert [part.balance for part in account.installments] == [20.0, 0.0]
    assert account.balance == 20.0
    _cancel(db, note)
    assert billing_receivables.get_receivable(db, OWNER, sale.receivable_id).balance == 120.0


def test_only_what_exceeds_the_debt_leaves_the_till(
    db,
    sent, # pylint: disable=unused-argument
    adjustments # pylint: disable=unused-argument
):
    '''Bs 30 still owed: a return of 100 takes those 30 and gives 70 back in cash.'''
    sale = _invoiced_credit_sale(db)
    for number, amount in ((1, 75.0), (2, 45.0)):
        billing_receivables.collect(db, OWNER, sale.receivable_id,
                                    CollectionIn(installment_number = number, amount = amount),
                                    CASHIER)
    note = _return(db, sale.sale_id)
    assert [(refund.method, refund.amount) for refund in note.refunds] == \
        [(CREDIT, 30.0), (CASH, 70.0)]
    assert billing_receivables.get_receivable(db, OWNER, sale.receivable_id).status is \
        AccountStatus.PAID
