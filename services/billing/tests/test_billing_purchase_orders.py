'''
    Purchase orders.

    What they protect: a sale that leaves a product below its minimum puts it
    in the branch's automatic draft once, with what brings it back to the
    minimum; a draft is adjusted and confirmed only with a supplier, its
    delivery date and a plan that holds; a confirmed order is received in
    parts, never more than it asks nor from another supplier, and closes once
    everything arrived: on the spot each delivery pays its voucher, on
    credit the vouchers come into force at the closing; a cancelled order
    expects nothing more and cancels what it had planned, unless on credit
    with goods received.
'''
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest

from core import utils
from core.exceptions import InvalidInputError
from core.utils import get_current_time_gmt
from controllers import billing_purchase_orders as controllers
from schemas.billing import (
    InstallmentIn,
    PaymentMethod,
    ProductPatch,
    PurchaseLineIn,
    PurchaseNoteIn,
    SaleLineIn
)
from schemas.billing_cash import VoucherStatus
from schemas.billing_catalog import SupplierIn
from schemas.billing_inventory import PurchaseOrderOrigin, PurchaseOrderStatus
from schemas.billing_purchase_orders import (
    OrderLineIn,
    PurchaseOrderError,
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrdersResponse
)
from schemas.billing_receivables import ReceivableError
from services import billing, billing_catalog, billing_purchase_orders, billing_purchases
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _laboratory,
    _receive,
    _register,
    _sell
)

orders = billing_purchase_orders
TODAY = get_current_time_gmt().date()
LINES = [OrderLineIn(sku = 'PARA500', quantity = 8)]


def _agreed(
    db,
    on_credit: bool = False,
    payments: list[InstallmentIn] | None = None
) -> PurchaseOrderIn:
    '''Eight units from the laboratory, delivered today; on the spot, Bs 24 that day.'''
    return PurchaseOrderIn(supplier_id = _laboratory(db), lines = LINES, delivery_date = TODAY,
                           on_credit = on_credit,
                           payments = payments or [InstallmentIn(due_date = TODAY, amount = 24)])


def _stocked(db) -> None:
    '''Ten units, minimum five.'''
    _register(db)
    billing.update_product(db, OWNER, 'PARA500', ProductPatch(min_stock = 5))
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                 sale_price = 6.0, expiry_date = LATER)])


def _confirmed(
    db,
    on_credit: bool = False
) -> PurchaseOrderOut:
    '''An order of 8 units from the laboratory, confirmed; on credit, two instalments.'''
    _stocked(db)
    plan = ([InstallmentIn(due_date = TODAY + timedelta(days = 30), amount = 12),
             InstallmentIn(due_date = TODAY + timedelta(days = 60), amount = 12)]
            if on_credit else None)
    draft = orders.create_order(db, OWNER, _agreed(db, on_credit, plan), CASHIER)
    return orders.confirm_order(db, OWNER, draft.order_id, CASHIER)


def _receive_against(
    db,
    order_id: str,
    quantity: float,
    supplier_id: int | None = None,
    on_credit: bool = False
):
    '''Receives `quantity` units against an order, by transfer or on credit.'''
    return billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
        supplier_id = supplier_id or _laboratory(db), purchase_order_id = order_id,
        payment_method = (PaymentMethod.CREDIT if on_credit else PaymentMethod.BANK_TRANSFER),
        receipt_number = None if on_credit else 'R-1',
        lines = [PurchaseLineIn(sku = 'PARA500', quantity = quantity, unit_cost = 3.0,
                                sale_price = 6.0)]), CASHIER)


def test_falling_below_the_minimum_drafts_an_order_once(db):
    '''Six sold of ten leaves four: one automatic draft line for one unit, not two.'''
    _stocked(db)
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 6)])
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 1)])
    drafts = orders.list_orders(db, OWNER, PurchaseOrderStatus.DRAFT).items
    assert [(draft.origin, len(draft.lines)) for draft in drafts] == \
        [(PurchaseOrderOrigin.AUTOMATIC, 1)]
    assert drafts[0].lines[0].quantity == 1.0


def test_a_draft_is_confirmed_only_with_a_supplier_and_its_plan(db):
    '''Without a supplier, ORDER_NEEDS_SUPPLIER; without its date or plan, refused too.'''
    _stocked(db)
    draft = orders.create_order(db, OWNER, PurchaseOrderIn(lines = LINES), CASHIER)
    with pytest.raises(InvalidInputError) as refused:
        orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert refused.value.detail == PurchaseOrderError.ORDER_NEEDS_SUPPLIER.value
    orders.update_order(db, OWNER, draft.order_id, PurchaseOrderIn(
        supplier_id = _laboratory(db), lines = LINES))
    with pytest.raises(InvalidInputError) as refused:
        orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert refused.value.detail == PurchaseOrderError.ORDER_NEEDS_DELIVERY_DATE.value
    orders.update_order(db, OWNER, draft.order_id, PurchaseOrderIn(
        supplier_id = _laboratory(db), lines = LINES, delivery_date = TODAY))
    with pytest.raises(InvalidInputError) as refused:
        orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert refused.value.detail == PurchaseOrderError.ORDER_NEEDS_PAYMENTS.value
    orders.update_order(db, OWNER, draft.order_id, _agreed(db))
    confirmed = orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert confirmed.status is PurchaseOrderStatus.CONFIRMED
    assert [(row.status, row.amount) for row in confirmed.vouchers] == \
        [(VoucherStatus.SCHEDULED, 24.0)]


@pytest.mark.parametrize(('on_credit', 'days', 'error'), [
    (False, [0, 30], PurchaseOrderError.ORDER_SINGLE_PAYMENT_ON_DELIVERY),
    (False, [5], PurchaseOrderError.ORDER_SINGLE_PAYMENT_ON_DELIVERY),
    (True, [30, 30], ReceivableError.INSTALLMENTS_OUT_OF_ORDER),
    (True, [-1, 30], PurchaseOrderError.ORDER_PAYMENT_BEFORE_DELIVERY)
])
def test_a_plan_that_does_not_hold_is_not_confirmed(
    db,
    on_credit,
    days,
    error
):
    '''On the spot, one payment on delivery; on credit, in order and none before it.'''
    _stocked(db)
    plan = [InstallmentIn(due_date = TODAY + timedelta(days = day), amount = 12) for day in days]
    draft = orders.create_order(db, OWNER, _agreed(db, on_credit, plan), CASHIER)
    with pytest.raises(InvalidInputError) as refused:
        orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert refused.value.detail == error.value


def test_an_order_on_the_spot_is_paid_by_each_delivery(db):
    '''Three and then five of eight: each pays its voucher, and the order closes.'''
    order = _confirmed(db)
    first = _receive_against(db, order.order_id, 3)
    assert orders.get_order(db, OWNER, order.order_id).lines[0].pending == 5.0
    assert (first.payment_method, first.voucher_number) == (PaymentMethod.BANK_TRANSFER, 1)
    purchase = _receive_against(db, order.order_id, 5)
    assert purchase.purchase_order_id == order.order_id
    closed = orders.get_order(db, OWNER, order.order_id)
    assert (closed.fully_received, closed.status) == (True, PurchaseOrderStatus.CLOSED)
    assert [(row.status, row.amount, row.document_number) for row in closed.vouchers] == [
        (VoucherStatus.PAID, 9.0, 'R-1'), (VoucherStatus.PAID, 15.0, 'R-1')]


def test_an_order_on_credit_owes_once_it_closes(db):
    '''Its vouchers stay SCHEDULED through a partial delivery and are DUE at the closing.'''
    order = _confirmed(db, on_credit = True)
    with pytest.raises(InvalidInputError) as refused:
        _receive_against(db, order.order_id, 3)
    assert refused.value.detail == PurchaseOrderError.ORDER_PAYMENT_MISMATCH.value
    _receive_against(db, order.order_id, 3, on_credit = True)
    assert {row.status for row in orders.get_order(db, OWNER, order.order_id).vouchers} == \
        {VoucherStatus.SCHEDULED}
    with pytest.raises(InvalidInputError) as kept:
        orders.cancel_order(db, OWNER, order.order_id)
    assert kept.value.detail == PurchaseOrderError.ORDER_PARTLY_RECEIVED_ON_CREDIT.value
    _receive_against(db, order.order_id, 5, on_credit = True)
    closed = orders.get_order(db, OWNER, order.order_id)
    assert closed.status is PurchaseOrderStatus.CLOSED
    assert [row.status for row in closed.vouchers] == [VoucherStatus.DUE] * 2


@pytest.mark.parametrize(('quantity', 'other_supplier', 'error'), [
    (9, False, PurchaseOrderError.ORDER_LINE_EXCEEDED),
    (1, True, PurchaseOrderError.ORDER_SUPPLIER_MISMATCH)
])
def test_an_order_never_receives_more_nor_from_another_supplier(
    db,
    quantity,
    other_supplier,
    error
):
    '''Nine of eight, or from a supplier the order is not for, is refused.'''
    order = _confirmed(db)
    supplier_id = None
    if other_supplier:
        kind = billing_catalog.list_suppliers(db, OWNER).items[0].supplier_type_id
        supplier_id = billing_catalog.create_supplier(db, OWNER, SupplierIn(
            supplier_type_id = kind, name = 'Droguería Demo', document = '5544332211')).id
    with pytest.raises(InvalidInputError) as refused:
        _receive_against(db, order.order_id, quantity, supplier_id)
    assert refused.value.detail == error.value


def test_a_cancelled_order_receives_nothing(db):
    '''Once cancelled, its plan is cancelled and it is not received.'''
    order = _confirmed(db)
    cancelled = orders.cancel_order(db, OWNER, order.order_id)
    assert [row.status for row in cancelled.vouchers] == [VoucherStatus.CANCELLED]
    with pytest.raises(InvalidInputError) as refused:
        _receive_against(db, order.order_id, 1)
    assert refused.value.detail == PurchaseOrderError.ORDER_NOT_CONFIRMED.value


def test_the_order_controllers_return_their_models(db):
    '''Each endpoint returns its model; changes are audited.'''
    _stocked(db)
    audited = []

    def _record(
        result, # pylint: disable=unused-argument
        kwargs, # pylint: disable=unused-argument
        spec
    ):
        audited.append(spec.action)
        return {}

    common = {'db': db, 'owner': OWNER, 'request': None, 'current_user': CASHIER}
    order = _agreed(db)
    with patch.object(utils, '_audit_payload', _record), \
            patch.object(utils, 'send_audit_event', AsyncMock()):
        created = asyncio.run(controllers.create_order_controller(order = order, **common))
        asyncio.run(controllers.update_order_controller(
            target = (created.order_id, order), **common))
        asyncio.run(controllers.confirm_order_controller(order_id = created.order_id, **common))
        one = asyncio.run(controllers.get_order_controller(order_id = created.order_id, **common))
        listed = asyncio.run(controllers.list_orders_controller(status = None, **common))
        asyncio.run(controllers.cancel_order_controller(order_id = created.order_id, **common))
    assert isinstance(one, PurchaseOrderOut) and isinstance(listed, PurchaseOrdersResponse)
    assert audited == ['CREATE', 'UPDATE', 'CONFIRM', 'CANCEL']
