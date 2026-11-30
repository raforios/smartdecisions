'''
    Controller-level tests for the cash tills: each endpoint returns its model
    assembled, and every change is audited.

    `request` is None, so no usage log leaves; the audit hook is replaced by a
    recorder.
'''
import asyncio
import json
from datetime import time
from unittest.mock import patch

import pytest

from core import utils
from core.db_connection import GET_DB_DEPENDENCY, GET_DB_TRANSACTION
from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from controllers import billing as billing_controllers
from controllers import billing_cash as controllers
from controllers import billing_catalog as catalog_controllers
from controllers import billing_expenses as expense_controllers
from controllers import billing_inventory as inventory_controllers
from controllers import billing_shop as shop_controllers
from routes import (
    billing as billing_routes,
    billing_cash as cash_routes,
    billing_catalog as catalog_routes,
    billing_customers as customers_routes,
    billing_inventory as inventory_routes,
    billing_manual as manual_routes,
    billing_returns as returns_routes,
    billing_reversals as reversals_routes,
    billing_shop as shop_routes,
    billing_siat as siat_routes
)
from schemas.billing import (
    BillingError,
    DateWindow,
    LotEdit,
    LotQuery,
    LotsResponse,
    ProductEdit,
    ProductIn,
    ProductOut,
    ProductPatch,
    ProductsResponse,
    PaymentMethod,
    PurchaseLineIn,
    PurchaseNoteIn,
    PurchaseNoteOut,
    PurchaseNotesResponse,
    SaleLineIn,
    SaleNoteIn,
    SaleNoteOut,
    SaleNotesResponse,
)
from schemas.billing_reports import BillingDashboard
from schemas.billing_cash import (
    CashAlertsResponse,
    CashCloseIn,
    CashOpenIn,
    CashSessionOut,
    CashSessionsResponse,
    CashSessionStatus,
    ExpenseCategoriesResponse,
    ExpenseCategoryIn,
    ExpenseCategoryOut,
    ExpenseIn,
    ExpenseOut,
    ExpenseQuery,
    ExpensesResponse,
    MovementStatus,
    TillClose,
    TillQuery,
    TillRef
)
from schemas.billing_catalog import (
    CategoryEdit,
    CategoryIn,
    ProductSupplierNew,
    ProductSupplierOut,
    SupplierEdit,
    SupplierIn,
    SupplierTypeEdit,
    SupplierTypeIn,
    SuppliersResponse
)
from schemas.billing_inventory import (
    AdjustmentIn,
    AdjustmentLineIn,
    AdjustmentOut,
    AdjustmentReason,
    MovementQuery,
    MovementsResponse,
    TransferIn,
    TransferLineIn,
    TransferOut
)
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
from schemas.billing_siat import InvoiceQrOut, InvoiceState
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
from tests.test_billing_sale_invoice import ( # pylint: disable=unused-import
    BUYER,
    _invoicing_shop,
    _sent
)

SELLER = 'vendedor@farmacia.bo'


@pytest.fixture(name = 'audited')
def _audited():
    '''
        Records every audit the controllers send, without reaching EVENTS.

        Returns:
            list: (entity, action) pairs, in order.
    '''
    calls: list = []

    def _record(
        result, # pylint: disable=unused-argument
        kwargs, # pylint: disable=unused-argument
        spec
    ):
        calls.append((spec.entity_name, spec.action))
        return {}

    async def _no_send(
        audit_data, # pylint: disable=unused-argument
        authorization # pylint: disable=unused-argument
    ):
        return None

    with patch.object(utils, '_audit_payload', _record), \
            patch.object(utils, 'send_audit_event', _no_send):
        yield calls


def _call(
    controller,
    current_user = SELLER,
    **arguments
):
    '''
        Runs a controller as the endpoint would, in the demo shop.

        Args:
            controller: The async controller.
            current_user (str): Who calls; SELLER unless the till matters.
            **arguments: Its specific arguments.

        Returns:
            Any: What it returned.
    '''
    return asyncio.run(controller(owner = OWNER, request = None, current_user = current_user,
                                  **arguments))


def test_every_till_action_is_audited_and_returns_its_model(
    db,
    audited
):
    '''Case 16: open and close audited; the reads are not.'''
    opened = _call(controllers.open_till_controller, db = db,
                   opening = CashOpenIn(opening_cash = 200))
    assert isinstance(opened, CashSessionOut)
    session_id = opened.session_id

    current = _call(controllers.current_till_controller, db = db)
    assert current.session_id == session_id

    one = _call(controllers.get_till_controller, db = db,
                ref = TillRef(session_id = session_id))
    assert one.expected_cash == 200

    listed = _call(controllers.list_tills_controller, db = db,
                   query = TillQuery())
    assert isinstance(listed, CashSessionsResponse)

    alerts = _call(controllers.till_alerts_controller, db = db,
                   is_manager = False)
    assert isinstance(alerts, CashAlertsResponse)

    closed = _call(controllers.close_till_controller, db = db,
                   target = TillClose(session_id = session_id,
                                      closing = CashCloseIn(counted_cash = 200)))
    assert closed.status is CashSessionStatus.CLOSED

    assert audited == [('CashSession', 'OPEN'), ('CashSession', 'CLOSE')]


def test_every_expense_action_is_audited_and_returns_its_model(
    db,
    audited
):
    '''Categories and expenses: the changes audited, the reads not.'''
    _call(controllers.open_till_controller, db = db, opening = CashOpenIn(opening_cash = 200))
    created = _call(expense_controllers.create_expense_category_controller, db = db,
                    category = ExpenseCategoryIn(name = 'Bolsas'))
    assert isinstance(created, ExpenseCategoryOut)
    renamed = _call(expense_controllers.update_expense_category_controller, db = db,
                    target = (created.category_id, ExpenseCategoryIn(name = 'Insumos')))
    assert renamed.name == 'Insumos'
    listed = _call(expense_controllers.list_expense_categories_controller, db = db)
    assert isinstance(listed, ExpenseCategoriesResponse)
    assert 'Insumos' in [one.name for one in listed.items]

    spent = _call(expense_controllers.add_expense_controller, db = db,
                  expense = ExpenseIn(category_id = created.category_id,
                                      payment_method = PaymentMethod.CASH, amount = 20,
                                      document_number = 'R-1'))
    assert isinstance(spent, ExpenseOut) and spent.cash_session_id
    one = _call(expense_controllers.get_expense_controller, db = db,
                expense_id = spent.expense_id)
    assert one.number == spent.number
    cancelled = _call(expense_controllers.cancel_expense_controller, db = db,
                      target = (spent.expense_id, False))
    assert cancelled.status is MovementStatus.CANCELLED
    expenses = _call(expense_controllers.list_expenses_controller, db = db,
                     query = ExpenseQuery())
    assert isinstance(expenses, ExpensesResponse) and expenses.amount == 0

    assert audited == [('CashSession', 'OPEN'), ('ExpenseCategory', 'CREATE'),
                       ('ExpenseCategory', 'UPDATE'), ('Expense', 'CREATE'),
                       ('Expense', 'CANCEL')]


# --- shop and dashboard -----------------------------------------------------

def test_the_shop_endpoints_return_their_models_and_audit_changes(
    db,
    audited
):
    '''Reading is not audited; saving the shop, its invoicing and its branches is.'''
    shop = _call(shop_controllers.get_shop_controller, db = db)
    assert isinstance(shop, ShopOut) and shop.trade_name == 'Farmacia Demo'
    saved = _call(shop_controllers.save_shop_controller, db = db,
                  shop = ShopIn(trade_name = 'Farmacia Central', sale_series = 'B'))
    assert (saved.trade_name, saved.sale_series) == ('Farmacia Central', 'B')

    invoicing = _call(shop_controllers.save_invoice_settings_controller, db = db,
                      settings = InvoiceSettingsIn(nit = '1234567', buyer_required = True))
    assert isinstance(invoicing, InvoiceSettingsOut)
    assert _call(shop_controllers.get_invoice_settings_controller, db = db).buyer_required

    branch = _call(shop_controllers.create_branch_controller, db = db,
                   branch = BranchIn(sin_code = 1, name = 'Sucursal Norte'))
    assert isinstance(branch, BranchOut)
    changed = _call(shop_controllers.update_branch_controller, db = db,
                    edit = BranchEdit(branch_id = branch.id, phone = '2223344'))
    assert changed.phone == '2223344'
    point = _call(shop_controllers.create_point_of_sale_controller, db = db,
                  point = PointOfSaleNew(branch_id = branch.id, sin_code = 1))
    assert isinstance(point, PointOfSaleOut)
    stopped = _call(shop_controllers.update_point_of_sale_controller, db = db,
                    edit = PointOfSaleEdit(point_id = point.id, is_active = False))
    assert not stopped.is_active
    branches = _call(shop_controllers.list_branches_controller, db = db)
    assert isinstance(branches, BranchesResponse) and branches.total == 2

    assert audited == [('Shop', 'UPSERT'), ('InvoiceSettings', 'UPDATE'),
                       ('Branch', 'CREATE'), ('Branch', 'UPDATE'),
                       ('PointOfSale', 'CREATE'), ('PointOfSale', 'UPDATE')]


def test_the_audit_record_of_a_shop_carries_its_till_alert_time(db):
    '''The shop saved with a time of day reaches EVENTS as text, not as an error.'''
    sent = []

    async def _capture(
        audit_data,
        authorization # pylint: disable=unused-argument
    ):
        sent.append(audit_data)

    with patch.object(utils, 'send_audit_event', _capture):
        _call(shop_controllers.save_shop_controller, db = db,
              shop = ShopIn(trade_name = 'Farmacia Central', cash_alert_time = time(20, 0)))
    assert json.loads(sent[0]['new_values'])['cash_alert_time'] == '20:00:00'


def test_the_catalogue_master_endpoints_return_their_models_and_audit_changes(
    db,
    audited
):
    '''Supplier types, suppliers, categories and who offers a product.'''
    kind = _call(catalog_controllers.create_supplier_type_controller, db = db,
                 data = SupplierTypeIn(name = 'Droguería'))
    _call(catalog_controllers.update_supplier_type_controller, db = db,
          data = SupplierTypeEdit(supplier_type_id = kind.id, name = 'Distribuidora'))
    # The fixture's laboratory and its type are there already.
    assert _call(catalog_controllers.list_supplier_types_controller, db = db).total == 2
    supplier = _call(catalog_controllers.create_supplier_controller, db = db,
                     data = SupplierIn(supplier_type_id = kind.id, name = 'Droguería Demo',
                                       document = '555'))
    _call(catalog_controllers.update_supplier_controller, db = db,
          data = SupplierEdit(supplier_id = supplier.id, credit_days = 15))
    assert isinstance(_call(catalog_controllers.list_suppliers_controller, db = db),
                      SuppliersResponse)
    category = _call(catalog_controllers.create_category_controller, db = db,
                     data = CategoryIn(name = 'Vitaminas'))
    _call(catalog_controllers.rename_category_controller, db = db,
          data = CategoryEdit(category_id = category.id, name = 'Suplementos'))
    assert _call(catalog_controllers.list_categories_controller, db = db).total == 1
    _register(db)
    link = _call(catalog_controllers.add_product_supplier_controller, db = db,
                 data = ProductSupplierNew(sku = 'PARA500', supplier_id = supplier.id))
    assert isinstance(link, ProductSupplierOut)
    assert _call(catalog_controllers.list_product_suppliers_controller, db = db,
                 sku = 'PARA500').total == 1
    assert audited == [('SupplierType', 'CREATE'), ('SupplierType', 'UPDATE'),
                       ('Supplier', 'CREATE'), ('Supplier', 'UPDATE'),
                       ('Category', 'CREATE'), ('Category', 'UPDATE'),
                       ('ProductSupplier', 'CREATE')]


def test_the_inventory_endpoints_return_their_models_and_audit_changes(
    db,
    audited
):
    '''The initial inventory, a transfer and the stock card.'''
    _register(db)
    branch = _call(shop_controllers.list_branches_controller, db = db).items[0]
    adjustment = _call(inventory_controllers.adjust_inventory_controller, db = db,
                       adjustment = AdjustmentIn(
                           branch_id = branch.id, reason = AdjustmentReason.INITIAL_LOAD,
                           lines = [AdjustmentLineIn(sku = 'PARA500', quantity = 5,
                                                     unit_cost = 3.0, sale_price = 6.0)]))
    assert isinstance(adjustment, AdjustmentOut)
    north = _call(shop_controllers.create_branch_controller, db = db,
                  branch = BranchIn(sin_code = 1, name = 'Norte'))
    transfer = _call(inventory_controllers.transfer_stock_controller, db = db,
                     transfer = TransferIn(from_branch_id = branch.id, to_branch_id = north.id,
                                           lines = [TransferLineIn(
                                               lot_id = adjustment.movements[0].lot_id,
                                               quantity = 2)]))
    assert isinstance(transfer, TransferOut)
    card = _call(inventory_controllers.list_movements_controller, db = db,
                 query = MovementQuery(sku = 'PARA500'))
    assert isinstance(card, MovementsResponse) and card.total == 3
    assert audited == [('InventoryAdjustment', 'CREATE'), ('Branch', 'CREATE'),
                       ('Transfer', 'CREATE')]


def test_the_dashboard_returns_its_model(db):
    '''Today's sale is on the dashboard of today.'''
    _register(db)
    _receive(db, [PurchaseLineIn(sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                                       sale_price = 6.0, expiry_date = LATER)])
    _sell(db, [SaleLineIn(sku = 'PARA500', quantity = 2)])
    board = _call(billing_controllers.dashboard_controller, db = db,
                  window = DateWindow())
    assert isinstance(board, BillingDashboard)
    assert (board.sales_count, board.sales_amount) == (1, 12.0)


# --- catalogue, lots and purchases ---------------------------------------------

def _dependencies(dependant) -> list:
    '''Every dependency of a route, however deep it is declared.'''
    return [found for dependency in dependant.dependencies
            for found in [dependency, *_dependencies(dependency)]]


def test_every_route_saves_in_one_transaction_before_answering():
    '''
        A route on the plain session would lose what it writes, and one on
        the request scope would commit after answering.
    '''
    modules = (billing_routes, cash_routes, catalog_routes, customers_routes, inventory_routes,
               manual_routes,
               returns_routes, reversals_routes, shop_routes, siat_routes)
    sessions = [dependency for module in modules for route in module.router.routes
                for dependency in _dependencies(route.dependant)
                if dependency.call in (GET_DB_DEPENDENCY, GET_DB_TRANSACTION)]
    assert sessions
    assert all(dependency.call is GET_DB_TRANSACTION and dependency.scope == 'function'
               for dependency in sessions)


def test_the_catalogue_endpoints_return_their_models(
    db,
    audited
):
    '''
        Register, edit, receive, list and re-price a SKU: the changes are
        audited, a repeated SKU and an unknown one answer with their codes.
    '''
    created = _call(billing_controllers.create_product_controller, db = db,
                    product = ProductIn(sku = 'PARA500', description = 'Paracetamol 500 mg',
                                        manufacturer_id = _laboratory(db)))
    assert isinstance(created, ProductOut)
    with pytest.raises(RegisterAlreadyExistsError) as repeated:
        _call(billing_controllers.create_product_controller, db = db,
              product = ProductIn(sku = 'PARA500', description = 'Otro',
                                  manufacturer_id = _laboratory(db)))
    assert repeated.value.detail == BillingError.SKU_ALREADY_EXISTS.value

    edited = _call(billing_controllers.update_product_controller, db = db,
                   edit = ProductEdit(sku = 'PARA500', patch = ProductPatch(min_stock = 5)))
    assert edited.min_stock == 5

    received = _call(billing_controllers.receive_purchase_controller, current_user = CASHIER,
                     db = db, note = PurchaseNoteIn(
                         supplier_id = _laboratory(db), receipt_number = 'R-1',
                         payment_method = PaymentMethod.BANK_TRANSFER, lines = [PurchaseLineIn(
                             sku = 'PARA500', quantity = 10, unit_cost = 3.0,
                             sale_price = 6.0, expiry_date = LATER)]))
    assert isinstance(received, PurchaseNoteOut)
    one = _call(billing_controllers.get_purchase_controller, db = db,
                purchase_id = received.purchase_id)
    assert one.purchase_id == received.purchase_id
    purchases = _call(billing_controllers.list_purchases_controller,
                      db = db, window = DateWindow())
    assert isinstance(purchases, PurchaseNotesResponse) and purchases.total == 1

    listed = _call(billing_controllers.list_products_controller, db = db,
                   only_active = True)
    assert isinstance(listed, ProductsResponse)
    assert listed.items[0].available_quantity == 10
    product = _call(billing_controllers.get_product_controller, db = db,
                    sku = 'PARA500')
    assert product.sale_price == 6.0

    lots = _call(billing_controllers.lots_controller, db = db,
                 query = LotQuery(sku = 'PARA500'))
    assert isinstance(lots, LotsResponse)
    repriced = _call(billing_controllers.reprice_lot_controller, db = db,
                     edit = LotEdit(sku = 'PARA500', lot_id = lots.items[0].lot_id,
                                    sale_price = 6.5))
    assert repriced.items[0].sale_price == 6.5

    with pytest.raises(RegisterNotFoundError) as unknown:
        _call(billing_controllers.get_product_controller, db = db,
              sku = 'NADA')
    assert unknown.value.detail == BillingError.PRODUCT_NOT_FOUND.value
    assert audited == [('Product', 'CREATE'), ('Product', 'UPDATE'),
                       ('PurchaseNote', 'CREATE'), ('Lot', 'REPRICE')]


# --- sales -----------------------------------------------------------------------

def test_a_sale_is_issued_audited_listed_and_its_qr_printed(
    db,
    audited,
    sent
):
    '''
        The sale path of the counter: issue an invoiced sale, its invoice
        PENDING until it is sent to the SIN, read it, list it and print its
        QR; a sale beyond the stock charges nothing.
    '''
    _invoicing_shop(db)
    note = _call(billing_controllers.issue_sale_controller, current_user = CASHIER,
                 db = db, note = SaleNoteIn(
                     lines = [SaleLineIn(sku = 'CONS1', quantity = 2)], buyer = BUYER))
    assert isinstance(note, SaleNoteOut)
    assert note.invoice.state is InvoiceState.PENDING and not sent
    submitted = _call(billing_controllers.submit_invoice_controller, db = db,
                      sale_id = note.sale_id)
    assert isinstance(submitted, SaleNoteOut)
    assert submitted.invoice.state is InvoiceState.ACCEPTED and len(sent) == 1

    one = _call(billing_controllers.get_sale_controller, db = db,
                sale_id = note.sale_id)
    assert one.sale_id == note.sale_id
    listed = _call(billing_controllers.list_sales_controller, db = db,
                   window = DateWindow())
    assert isinstance(listed, SaleNotesResponse) and listed.total == 1
    qr = _call(billing_controllers.sale_qr_controller, db = db,
               sale_id = note.sale_id)
    assert isinstance(qr, InvoiceQrOut) and qr.svg.startswith('<svg')

    with pytest.raises(InvalidInputError) as refused:
        _call(billing_controllers.issue_sale_controller, current_user = CASHIER,
              db = db, note = SaleNoteIn(
                  lines = [SaleLineIn(sku = 'CONS1', quantity = 99)], buyer = BUYER))
    assert refused.value.detail == BillingError.INSUFFICIENT_STOCK.value
    assert audited == [('SaleNote', 'ISSUE'), ('SaleNote', 'SUBMIT_INVOICE')]
