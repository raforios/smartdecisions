'''
    BILLING's relational model (docs/billing/modelo_datos_tecnico.md): every
    table hangs from the shop, nothing is a JSON document, the constraints
    the model promises hold, and the relations reach what the flow needs.
'''
from datetime import date

import pytest
from sqlalchemy import JSON, Enum, ForeignKeyConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.schema import CreateTable

from core.db_connection import ENGINE, Base
from models import MODEL_TABLES
from models.billing import Branch, PointOfSale, Shop
from models.billing_cash import Expense, ExpenseCategory
from models.billing_catalog import Product, Supplier, SupplierType
from models.billing_inventory import InventoryMovement, Lot, Stock, Transfer
from models.billing_sales import Sale, SaleAllocation, SaleLine
from schemas.billing import PaymentMethod
from schemas.billing_inventory import MovementType

ROOT = 'billing_shops'
# The service's own values: they belong to no shop (CLAUDE.md §5).
UNRELATED = {'billing_parameters'}


@pytest.fixture(name = 'db')
def fixture_db():
    '''A session on the model's empty tables; dropped after the test.'''
    Base.metadata.create_all(ENGINE, tables = MODEL_TABLES)
    session = Session(ENGINE)
    yield session
    session.rollback()
    session.close()
    Base.metadata.drop_all(ENGINE, tables = MODEL_TABLES)


def _parents(table) -> set[str]:
    '''The tables one table points to.'''
    return {constraint.referred_table.name for constraint in table.constraints
            if isinstance(constraint, ForeignKeyConstraint)}


def _reaches_root(
    name: str,
    tables: dict,
    seen: frozenset = frozenset()
) -> bool:
    '''Whether a table reaches the shop through its foreign keys.'''
    if name == ROOT:
        return True
    return any(_reaches_root(parent, tables, seen | {name})
               for parent in _parents(tables[name]) - seen)


def _shop(db: Session) -> Shop:
    '''A shop with one branch and its point of sale.'''
    shop = Shop(owner = 'shop@farmacia.bo', trade_name = 'The Pharma',
                sale_series = 'A', purchase_series = 'C', order_series = 'OC',
                expense_series = 'E')
    branch = Branch(shop = shop, sin_code = 0, name = 'Casa matriz')
    branch.points_of_sale.append(PointOfSale(sin_code = 0))
    db.add(shop)
    db.flush()
    return shop


def _product(
    db: Session,
    shop: Shop
) -> Product:
    '''A product made by a laboratory, which is a supplier.'''
    laboratory = SupplierType(shop_id = shop.id, name = 'Laboratorio', is_manufacturer = True)
    maker = Supplier(shop_id = shop.id, supplier_type = laboratory, document = '1020304',
                     name = 'Lab Demo')
    product = Product(shop_id = shop.id, sku = 'PARA500', description = 'Paracetamol 500 mg',
                      unit = 'UNIT', manufacturer = maker)
    db.add(product)
    db.flush()
    return product


def test_the_model_has_every_table_of_the_document():
    '''Forty-six tables, all with the service's prefix and no `t_`.'''
    configure_mappers()
    assert len(MODEL_TABLES) == 46
    assert all(table.name.startswith('billing_') for table in MODEL_TABLES)


def test_every_table_hangs_from_the_shop():
    '''The shop is the root: a row of one shop cannot belong to another.'''
    tables = {table.name: table for table in MODEL_TABLES}
    loose = [name for name in tables
             if name not in UNRELATED and not _reaches_root(name, tables)]
    assert not loose


def test_nothing_is_a_json_document():
    '''First normal form: details are child tables, not JSON columns.'''
    documents = [f'{table.name}.{column.name}' for table in MODEL_TABLES
                 for column in table.columns if isinstance(column.type, JSON)]
    assert not documents


def test_every_state_is_a_postgresql_enum():
    '''A state is a native ENUM type with the service's prefix, never free text.'''
    states = [column.type for table in MODEL_TABLES for column in table.columns
              if isinstance(column.type, Enum)]
    assert states
    assert all(kind.native_enum and kind.name.startswith('billing_') for kind in states)


def test_every_table_compiles_for_postgresql():
    '''What SQLAlchemy creates on startup is valid PostgreSQL.'''
    for table in MODEL_TABLES:
        assert 'CREATE TABLE' in str(CreateTable(table).compile(dialect = postgresql.dialect()))


def test_a_sale_reaches_the_lot_through_the_stock_card(db):
    '''Each unit sold points to its movement, and the movement to its lot.'''
    shop = _shop(db)
    branch, point = shop.branches[0], shop.branches[0].points_of_sale[0]
    product = _product(db, shop)
    lot = Lot(product = product, unit_cost = 3.0, sale_price = 6.0,
              expiry_date = date(2027, 5, 31))
    db.add_all([lot, Stock(branch_id = branch.id, lot = lot, quantity = 10)])
    db.flush()
    out = InventoryMovement(branch_id = branch.id, lot = lot, quantity = -2,
                            movement_type = MovementType.SALE)
    sale = Sale(shop_id = shop.id, point_of_sale_id = point.id, series = 'A', number = 1,
                subtotal = 12, total = 12)
    sale.lines.append(SaleLine(product_id = product.id, description = product.description,
                               quantity = 2, subtotal = 12, total = 12,
                               allocations = [SaleAllocation(movement = out,
                                                             unit_price = 6.0)]))
    db.add(sale)
    db.flush()
    allocation = sale.lines[0].allocations[0]
    assert allocation.movement.lot.product.manufacturer.supplier_type.is_manufacturer
    assert -allocation.movement.quantity == sale.lines[0].quantity


def test_a_balance_never_goes_below_zero(db):
    '''The stock of a lot in a branch cannot be negative.'''
    shop = _shop(db)
    lot = Lot(product = _product(db, shop), unit_cost = 3.0, sale_price = 6.0)
    db.add(Stock(branch_id = shop.branches[0].id, lot = lot, quantity = -1))
    with pytest.raises(IntegrityError):
        db.flush()


def test_a_transfer_goes_between_two_branches(db):
    '''A branch does not send stock to itself.'''
    branch_id = _shop(db).branches[0].id
    db.add(Transfer(from_branch_id = branch_id, to_branch_id = branch_id))
    with pytest.raises(IntegrityError):
        db.flush()


def test_an_expense_pays_one_thing_at_most(db):
    '''A purchase on the spot or an instalment payable, never both.'''
    shop = _shop(db)
    category = ExpenseCategory(shop_id = shop.id, name = 'Pago a proveedor')
    db.add(category)
    db.flush()
    db.add(Expense(shop_id = shop.id, branch_id = shop.branches[0].id,
                   expense_category_id = category.id, purchase_id = 1,
                   payable_installment_id = 1, series = 'E', number = 1,
                   payment_method = PaymentMethod.CASH, amount = 10,
                   expense_date = date(2026, 11, 11)))
    with pytest.raises(IntegrityError):
        db.flush()


def test_a_sku_is_unique_within_its_shop(db):
    '''Two products of one shop cannot share a SKU.'''
    shop = _shop(db)
    _product(db, shop)
    db.add(Product(shop_id = shop.id, sku = 'PARA500', description = 'Otro', unit = 'UNIT'))
    with pytest.raises(IntegrityError):
        db.flush()


def test_an_expense_says_what_it_is(db):
    '''Without a category it must pay a supplier debt: a purchase or an instalment.'''
    shop = _shop(db)
    db.add(Expense(shop_id = shop.id, branch_id = shop.branches[0].id, series = 'E',
                   number = 1, payment_method = PaymentMethod.CASH, amount = 10,
                   expense_date = date(2026, 11, 12)))
    with pytest.raises(IntegrityError):
        db.flush()
