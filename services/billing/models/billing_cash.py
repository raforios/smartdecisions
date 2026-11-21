'''
    Billing Models: tills, expenses, and accounts receivable and payable.

    A till keeps no movements of its own: what it should hold at closing comes
    from its opening cash and from the cash sales, instalment collections,
    expenses, supplier payments and refunds that point to it. An expense is
    what the shop pays to keep running, always within an open till, with its
    type and its numbered voucher (boleta de egreso).

    A sale on credit opens an account receivable with its plan of
    instalments. A purchase opens an account payable with its payment
    vouchers: one on the spot, or one per instalment on credit.
'''
from sqlalchemy import (
    Boolean,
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
from models.billing_columns import USER_LENGTH, created_stamp, enum_of, money, parent, user
from schemas.billing import PaymentMethod
from schemas.billing_cash import AccountStatus, CashSessionStatus, MovementStatus, VoucherStatus


class CashSession(Base):  # pylint: disable=too-few-public-methods
    '''
        A till: one user's shift at a point of sale, for one business day.
    '''
    __tablename__ = 'billing_cash_sessions'
    __table_args__ = (Index('ix_billing_cash_sessions_pos_day', 'point_of_sale_id',
                            'business_day'),)

    id = Column(Integer, primary_key = True, index = True)
    point_of_sale_id = parent('billing_points_of_sale')
    user_email = Column(String(USER_LENGTH), nullable = False)
    status = Column(enum_of(CashSessionStatus), nullable = False,
                    default = CashSessionStatus.OPEN)
    business_day = Column(Date, nullable = False)
    opening_cash = Column(money(), nullable = False, default = 0)
    counted_cash = Column(money(), nullable = True)
    note = Column(Text, nullable = True)
    created_at = created_stamp()
    closed_at = Column(DateTime(timezone = True), nullable = True)
    closed_by = user()


class ExpenseCategory(Base):  # pylint: disable=too-few-public-methods
    '''
        What the shop spends on (supplier payment, services, rent, petty
        cash); the shop adds its own.
    '''
    __tablename__ = 'billing_expense_categories'
    __table_args__ = (UniqueConstraint('shop_id', 'name'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    name = Column(String(80), nullable = False)
    requires_invoice = Column(Boolean, nullable = False, default = False)
    is_active = Column(Boolean, nullable = False, default = True)
    created_at = created_stamp()


class Expense(Base):  # pylint: disable=too-few-public-methods
    '''
        Money the shop paid to keep running, with its voucher number and the
        type the shop gave it. It is paid within an open till, whatever the
        method; only cash leaves it.
    '''
    __tablename__ = 'billing_expenses'
    __table_args__ = (
        UniqueConstraint('shop_id', 'series', 'number'),
        Index('ix_billing_expenses_shop_date', 'shop_id', 'expense_date'),
        CheckConstraint('amount > 0', name = 'ck_billing_expense_amount'),
    )

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    branch_id = parent('billing_branches')
    expense_category_id = parent('billing_expense_categories')
    supplier_id = parent('billing_suppliers', nullable = True)
    cash_session_id = parent('billing_cash_sessions')
    series = Column(String(10), nullable = False)
    number = Column(Integer, nullable = False)
    payment_method = Column(enum_of(PaymentMethod), nullable = False)
    amount = Column(money(), nullable = False)
    expense_date = Column(Date, nullable = False)
    document_number = Column(String(60), nullable = True)
    description = Column(String(300), nullable = True)
    status = Column(enum_of(MovementStatus), nullable = False, default = MovementStatus.ACTIVE)
    created_by = user()
    created_at = created_stamp()
    cancelled_at = Column(DateTime(timezone = True), nullable = True)
    cancelled_by = user()

    category = relationship('ExpenseCategory')


class Receivable(Base):  # pylint: disable=too-few-public-methods
    '''
        A sale on credit: what the customer owes, in instalments. The amount
        financed is the sale's CREDIT payment; what is still owed comes from
        the instalments and their collections.
    '''
    __tablename__ = 'billing_receivables'

    id = Column(Integer, primary_key = True, index = True)
    sale_id = parent('billing_sales', unique = True)
    status = Column(enum_of(AccountStatus), nullable = False, default = AccountStatus.OPEN)
    created_at = created_stamp()

    sale = relationship('Sale', back_populates = 'receivable')
    installments = relationship('Installment', back_populates = 'receivable',
                                cascade = 'all, delete-orphan')


class Installment(Base):  # pylint: disable=too-few-public-methods
    '''
        One instalment of a sale on credit: when it is due and how much.
    '''
    __tablename__ = 'billing_installments'
    __table_args__ = (UniqueConstraint('receivable_id', 'number'),
                      CheckConstraint('amount > 0', name = 'ck_billing_installment_amount'))

    id = Column(Integer, primary_key = True, index = True)
    receivable_id = parent('billing_receivables', cascade = True)
    number = Column(Integer, nullable = False)
    due_date = Column(Date, nullable = False)
    amount = Column(money(), nullable = False)
    created_at = created_stamp()

    receivable = relationship('Receivable', back_populates = 'installments')
    collections = relationship('Collection', back_populates = 'installment')
    adjustments = relationship('InstallmentAdjustment', back_populates = 'installment',
                               cascade = 'all, delete-orphan')


class Collection(Base):  # pylint: disable=too-few-public-methods
    '''
        Money collected for an instalment. In cash, it enters the till it
        points to.
    '''
    __tablename__ = 'billing_collections'
    __table_args__ = (CheckConstraint('amount > 0', name = 'ck_billing_collection_amount'),)

    id = Column(Integer, primary_key = True, index = True)
    installment_id = parent('billing_installments')
    cash_session_id = parent('billing_cash_sessions')
    payment_method = Column(enum_of(PaymentMethod), nullable = False)
    amount = Column(money(), nullable = False)
    status = Column(enum_of(MovementStatus), nullable = False, default = MovementStatus.ACTIVE)
    collected_by = user()
    created_at = created_stamp()
    cancelled_at = Column(DateTime(timezone = True), nullable = True)
    cancelled_by = user()

    installment = relationship('Installment', back_populates = 'collections')


class InstallmentAdjustment(Base):  # pylint: disable=too-few-public-methods
    '''
        What a return took off an instalment of a sale on credit: the units
        come back against what is still owed, from the last instalment
        backwards, and only the excess leaves the till. It counts while its
        credit note stands: cancelling the note gives the debt back without
        touching this row.
    '''
    __tablename__ = 'billing_installment_adjustments'
    __table_args__ = (CheckConstraint('amount > 0', name = 'ck_billing_adjustment_amount'),)

    id = Column(Integer, primary_key = True, index = True)
    installment_id = parent('billing_installments', cascade = True)
    credit_note_id = parent('billing_credit_notes')
    amount = Column(money(), nullable = False)
    created_at = created_stamp()

    installment = relationship('Installment', back_populates = 'adjustments')
    credit_note = relationship('CreditNote')


class Payable(Base):  # pylint: disable=too-few-public-methods
    '''
        What a purchase owes its supplier, in payment vouchers: planned with
        its order, or brought by a delivery without one. The supplier comes
        from the order or the delivery.
    '''
    __tablename__ = 'billing_payables'
    __table_args__ = (CheckConstraint(
        '(purchase_order_id IS NULL) <> (purchase_id IS NULL)',
        name = 'ck_billing_payable_order_or_purchase'),)

    id = Column(Integer, primary_key = True, index = True)
    purchase_order_id = parent('billing_purchase_orders', nullable = True, unique = True)
    purchase_id = parent('billing_purchases', nullable = True, unique = True)
    on_credit = Column(Boolean, nullable = False)
    status = Column(enum_of(AccountStatus), nullable = False, default = AccountStatus.OPEN)
    created_at = created_stamp()

    purchase_order = relationship('PurchaseOrder', back_populates = 'payable')
    purchase = relationship('Purchase', back_populates = 'payable')
    installments = relationship('PayableInstallment', back_populates = 'payable',
                                cascade = 'all, delete-orphan')


class PayableInstallment(Base):  # pylint: disable=too-few-public-methods
    '''
        A payment voucher: one instalment on credit, or the payment of a
        delivery on the spot. It is paid whole, within the payer's open
        till, and closed with the supplier's invoice or receipt number.
    '''
    __tablename__ = 'billing_payable_installments'
    __table_args__ = (UniqueConstraint('payable_id', 'number'),
                      CheckConstraint('amount > 0',
                                      name = 'ck_billing_payable_installment_amount'))

    id = Column(Integer, primary_key = True, index = True)
    payable_id = parent('billing_payables', cascade = True)
    number = Column(Integer, nullable = False)
    due_date = Column(Date, nullable = False)
    amount = Column(money(), nullable = False)
    status = Column(enum_of(VoucherStatus), nullable = False, default = VoucherStatus.SCHEDULED)
    purchase_id = parent('billing_purchases', nullable = True)
    payment_method = Column(enum_of(PaymentMethod), nullable = True)
    document_number = Column(String(60), nullable = True)
    cash_session_id = parent('billing_cash_sessions', nullable = True)
    paid_by = user()
    paid_at = Column(DateTime(timezone = True), nullable = True)
    created_at = created_stamp()

    payable = relationship('Payable', back_populates = 'installments')
    purchase = relationship('Purchase')
