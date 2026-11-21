'''
    Billing Models: the inventory and the purchases.

    The stock card (kárdex) is the source of the inventory: every unit that
    enters or leaves a lot in a branch is a movement, and the reversal of one
    points to the movement it undoes. `Stock` keeps the balance of each lot in
    each branch — the sum of its movements — so a sale can take units with a
    conditioned UPDATE and two tills never sell the last box; a balance only
    changes together with its movement, in the same transaction.

    A received line of a purchase is a lot: it carries its cost, price, code
    and expiry, and its quantity is its PURCHASE movement.
'''
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.billing_columns import created_stamp, enum_of, money, parent, units, user
from schemas.billing_inventory import (
    AdjustmentReason,
    MovementType,
    PurchaseOrderOrigin,
    PurchaseOrderStatus
)


class Lot(Base):  # pylint: disable=too-few-public-methods
    '''
        A batch of a product, as it was received. Without a purchase it came
        with the initial inventory.
    '''
    __tablename__ = 'billing_lots'
    __table_args__ = (Index('ix_billing_lots_product_expiry', 'product_id', 'expiry_date'),)

    id = Column(Integer, primary_key = True, index = True)
    product_id = parent('billing_products')
    purchase_id = parent('billing_purchases', nullable = True)
    purchase_order_line_id = parent('billing_purchase_order_lines', nullable = True)
    lot_code = Column(String(60), nullable = True)
    expiry_date = Column(Date, nullable = True)
    unit_cost = Column(money(), nullable = False)
    sale_price = Column(money(), nullable = False)
    created_at = created_stamp()

    product = relationship('Product', back_populates = 'lots')
    purchase = relationship('Purchase', back_populates = 'lots')
    purchase_order_line = relationship('PurchaseOrderLine', back_populates = 'lots')
    stock = relationship('Stock', back_populates = 'lot')
    movements = relationship('InventoryMovement', back_populates = 'lot')


class Stock(Base):  # pylint: disable=too-few-public-methods
    '''
        What is left of a lot in a branch: the sum of its movements, kept to
        lock it (see the module).
    '''
    __tablename__ = 'billing_stock'
    __table_args__ = (UniqueConstraint('branch_id', 'lot_id'),
                      CheckConstraint('quantity >= 0', name = 'ck_billing_stock_not_negative'))

    id = Column(Integer, primary_key = True, index = True)
    branch_id = parent('billing_branches')
    lot_id = parent('billing_lots')
    quantity = Column(units(), nullable = False, default = 0)
    updated_at = Column(DateTime(timezone = True), nullable = True)

    lot = relationship('Lot', back_populates = 'stock')


class InventoryMovement(Base):  # pylint: disable=too-few-public-methods
    '''
        One entry of the stock card: units of a lot entering (+) or leaving
        (-) a branch, and why. A sale or a return points to its movement; an
        adjustment or a transfer explains its own.
    '''
    __tablename__ = 'billing_inventory_movements'
    __table_args__ = (
        Index('ix_billing_movements_branch_lot', 'branch_id', 'lot_id', 'created_at'),
        CheckConstraint('quantity <> 0', name = 'ck_billing_movement_moves'),
        CheckConstraint('adjustment_id IS NULL OR transfer_id IS NULL',
                        name = 'ck_billing_movement_one_origin'),
    )

    id = Column(Integer, primary_key = True, index = True)
    branch_id = parent('billing_branches')
    lot_id = parent('billing_lots')
    movement_type = Column(enum_of(MovementType), nullable = False)
    quantity = Column(units(), nullable = False)
    adjustment_id = parent('billing_inventory_adjustments', nullable = True)
    transfer_id = parent('billing_transfers', nullable = True)
    reverses_movement_id = parent('billing_inventory_movements', nullable = True)
    created_by = user()
    created_at = created_stamp()

    lot = relationship('Lot', back_populates = 'movements')
    adjustment = relationship('InventoryAdjustment', back_populates = 'movements')
    transfer = relationship('Transfer', back_populates = 'movements')
    reverses = relationship('InventoryMovement', remote_side = [id])


class InventoryAdjustment(Base):  # pylint: disable=too-few-public-methods
    '''
        Stock changed by hand, and why: the initial inventory, a count,
        damage, expiry.
    '''
    __tablename__ = 'billing_inventory_adjustments'

    id = Column(Integer, primary_key = True, index = True)
    branch_id = parent('billing_branches')
    reason = Column(enum_of(AdjustmentReason), nullable = False)
    note = Column(Text, nullable = True)
    created_by = user()
    created_at = created_stamp()

    movements = relationship('InventoryMovement', back_populates = 'adjustment')


class Transfer(Base):  # pylint: disable=too-few-public-methods
    '''
        Units sent from one branch to another, out and in at once (kept simple on purpose).
    '''
    __tablename__ = 'billing_transfers'
    __table_args__ = (CheckConstraint('from_branch_id <> to_branch_id',
                                      name = 'ck_billing_transfer_two_branches'),)

    id = Column(Integer, primary_key = True, index = True)
    from_branch_id = parent('billing_branches')
    to_branch_id = parent('billing_branches')
    note = Column(Text, nullable = True)
    created_by = user()
    created_at = created_stamp()

    movements = relationship('InventoryMovement', back_populates = 'transfer')


class PurchaseOrder(Base):  # pylint: disable=too-few-public-methods
    '''
        A purchase order: born as a draft when stock falls below the minimum
        (or by hand), adjusted, confirmed with its delivery date and payment
        plan (its account payable), received in parts and closed once all
        arrived. Its supplier may be missing while it is a draft.
    '''
    __tablename__ = 'billing_purchase_orders'
    __table_args__ = (UniqueConstraint('shop_id', 'series', 'number'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    branch_id = parent('billing_branches')
    supplier_id = parent('billing_suppliers', nullable = True)
    series = Column(String(10), nullable = False)
    number = Column(Integer, nullable = False)
    origin = Column(enum_of(PurchaseOrderOrigin), nullable = False)
    status = Column(enum_of(PurchaseOrderStatus), nullable = False,
                    default = PurchaseOrderStatus.DRAFT)
    notes = Column(Text, nullable = True)
    delivery_date = Column(Date, nullable = True)
    created_by = user()
    created_at = created_stamp()
    confirmed_at = Column(DateTime(timezone = True), nullable = True)
    confirmed_by = user()

    lines = relationship('PurchaseOrderLine', back_populates = 'purchase_order',
                         cascade = 'all, delete-orphan')
    purchases = relationship('Purchase', back_populates = 'purchase_order')
    supplier = relationship('Supplier')
    payable = relationship('Payable', back_populates = 'purchase_order', uselist = False)


class PurchaseOrderLine(Base):  # pylint: disable=too-few-public-methods
    '''
        What a purchase order asks for. What was received comes from the
        lots that point to it.
    '''
    __tablename__ = 'billing_purchase_order_lines'
    __table_args__ = (CheckConstraint('quantity > 0', name = 'ck_billing_order_line_quantity'),)

    id = Column(Integer, primary_key = True, index = True)
    purchase_order_id = parent('billing_purchase_orders', cascade = True)
    product_id = parent('billing_products')
    quantity = Column(units(), nullable = False)
    expected_unit_cost = Column(money(), nullable = True)
    created_at = created_stamp()

    purchase_order = relationship('PurchaseOrder', back_populates = 'lines')
    product = relationship('Product')
    lots = relationship('Lot', back_populates = 'purchase_order_line')


class Purchase(Base):  # pylint: disable=too-few-public-methods
    '''
        A delivery received from a supplier (nota de ingreso), with or
        without an order. Its lines are its lots; its total comes from them.
    '''
    __tablename__ = 'billing_purchases'
    __table_args__ = (UniqueConstraint('shop_id', 'series', 'number'),
                      Index('ix_billing_purchases_shop_created', 'shop_id', 'created_at'))

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    branch_id = parent('billing_branches')
    supplier_id = parent('billing_suppliers')
    purchase_order_id = parent('billing_purchase_orders', nullable = True)
    series = Column(String(10), nullable = False)
    number = Column(Integer, nullable = False)
    supplier_invoice_number = Column(String(40), nullable = True)
    supplier_invoice_date = Column(Date, nullable = True)
    notes = Column(Text, nullable = True)
    created_by = user()
    created_at = created_stamp()

    supplier = relationship('Supplier')
    purchase_order = relationship('PurchaseOrder', back_populates = 'purchases')
    lots = relationship('Lot', back_populates = 'purchase')
    payable = relationship('Payable', back_populates = 'purchase', uselist = False)
