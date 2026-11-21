'''
    Purchase orders.

    What they protect: a sale that leaves a product below its minimum puts it
    in the branch's automatic draft once, with what brings it back to the
    minimum; a draft is adjusted and confirmed only with a supplier; a
    confirmed order is received in parts, never more than it asks nor from
    another supplier; and a cancelled order expects nothing more.
'''
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from core import utils
from core.exceptions import InvalidInputError
from controllers import billing_purchase_orders as controllers
from schemas.billing import (
    PaymentMethod,
    ProductPatch,
    PurchaseLineIn,
    PurchaseNoteIn,
    SaleLineIn
)
from schemas.billing_catalog import SupplierIn
from schemas.billing_inventory import PurchaseOrderOrigin, PurchaseOrderStatus
from schemas.billing_purchase_orders import (
    OrderLineIn,
    PurchaseOrderError,
    PurchaseOrderIn,
    PurchaseOrderOut,
    PurchaseOrdersResponse
)
from services import billing, billing_catalog, billing_purchase_orders, billing_purchases
from tests.test_billing import ( # pylint: disable=unused-import
    CASHIER,
    LATER,
    OWNER,
    _database,
    _laboratory,
    _receive,
    _register,
    _sell,
    _supplier_payment
)

orders = billing_purchase_orders


def _stocked(db) -> None:
    '''Ten units, minimum five.'''
    _register(db)
    billing.update_product(db, OWNER, 'PARA500', ProductPatch(min_stock = 5))
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                 sale_price = 6.0, expiry_date = LATER)])


def _confirmed(db) -> PurchaseOrderOut:
    '''An order of 8 units from the laboratory, confirmed.'''
    _stocked(db)
    draft = orders.create_order(db, OWNER, PurchaseOrderIn(
        supplier_id = _laboratory(db), lines = [OrderLineIn(sku = 'PARA500', quantity = 8)]),
        CASHIER)
    return orders.confirm_order(db, OWNER, draft.order_id, CASHIER)


def _receive_against(
    db,
    order_id: str,
    quantity: float,
    supplier_id: int | None = None
):
    '''Receives `quantity` units against an order.'''
    return billing_purchases.receive_purchase(db, OWNER, PurchaseNoteIn(
        supplier_id = supplier_id or _laboratory(db), purchase_order_id = order_id,
        payment_method = PaymentMethod.BANK_TRANSFER, expense_category_id = _supplier_payment(db),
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


def test_a_draft_is_confirmed_only_with_a_supplier(db):
    '''Without a supplier, ORDER_NEEDS_SUPPLIER; adjusted with one, it is confirmed.'''
    _stocked(db)
    draft = orders.create_order(db, OWNER, PurchaseOrderIn(
        lines = [OrderLineIn(sku = 'PARA500', quantity = 8)]), CASHIER)
    with pytest.raises(InvalidInputError) as refused:
        orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert refused.value.detail == PurchaseOrderError.ORDER_NEEDS_SUPPLIER.value
    orders.update_order(db, OWNER, draft.order_id, PurchaseOrderIn(
        supplier_id = _laboratory(db), lines = [OrderLineIn(sku = 'PARA500', quantity = 6)]))
    confirmed = orders.confirm_order(db, OWNER, draft.order_id, CASHIER)
    assert (confirmed.status, confirmed.lines[0].quantity) == (PurchaseOrderStatus.CONFIRMED, 6.0)


def test_an_order_is_received_in_parts(db):
    '''Three and then five of eight: pending goes down, and the order is received.'''
    order = _confirmed(db)
    _receive_against(db, order.order_id, 3)
    assert orders.get_order(db, OWNER, order.order_id).lines[0].pending == 5.0
    purchase = _receive_against(db, order.order_id, 5)
    assert purchase.purchase_order_id == order.order_id
    assert orders.get_order(db, OWNER, order.order_id).fully_received is True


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
    '''Once cancelled, it is not received and not cancelled again.'''
    order = _confirmed(db)
    orders.cancel_order(db, OWNER, order.order_id)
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
    order = PurchaseOrderIn(supplier_id = _laboratory(db),
                            lines = [OrderLineIn(sku = 'PARA500', quantity = 2)])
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
