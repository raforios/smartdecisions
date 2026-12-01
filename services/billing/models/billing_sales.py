'''
    Billing Models: customers, sales, invoices and credit notes.

    The sale is registered before it is invoiced: its
    invoice is a row of its own, 0..1 per sale — it exists only when the
    buyer asks for one — and is born PENDING. Each unit sold points to the
    movement of the stock card it left with, at the price of that moment;
    each unit returned, to the allocation it came from and to the movement it
    entered with.

    Amounts issued (subtotal, discount, total, what a credit note returns)
    are stored as issued and rounded: recalculating them would change a
    document the SIN already received. The invoice keeps the buyer as it was
    issued, whatever the customer master says later.
'''
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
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
from schemas.billing import PaymentMethod, SaleStatus
from schemas.billing_siat import InvoiceState, SiatMessageKind


class Customer(Base):  # pylint: disable=too-few-public-methods
    '''
        A buyer of the shop, by its NIT or CI. Described once, here
        (`.claude/rules/datos.md`).
    '''
    __tablename__ = 'billing_customers'
    __table_args__ = (UniqueConstraint('shop_id', 'document'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    document = Column(String(40), nullable = False)
    document_type = Column(Integer, nullable = True)
    name = Column(String(200), nullable = True)
    email = Column(String(254), nullable = True)
    last_invoiced_at = Column(DateTime(timezone = True), nullable = True)
    created_by = user()
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)
    updated_by = user()

    sales = relationship('Sale', back_populates = 'customer')


class Sale(Base):  # pylint: disable=too-few-public-methods
    '''
        A sale note. `sold_by` is who sold and `created_by` who took the
        money. Without a till it is a transcribed paper invoice. A sale that
        comes from an exchange points to the sale it replaced.
    '''
    __tablename__ = 'billing_sales'
    __table_args__ = (UniqueConstraint('shop_id', 'series', 'number'),
                      Index('ix_billing_sales_shop_created', 'shop_id', 'created_at'))

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    point_of_sale_id = parent('billing_points_of_sale')
    series = Column(String(10), nullable = False)
    number = Column(Integer, nullable = False)
    status = Column(enum_of(SaleStatus), nullable = False, default = SaleStatus.ISSUED)
    customer_id = parent('billing_customers', nullable = True)
    cash_session_id = parent('billing_cash_sessions', nullable = True)
    sold_by = user()
    subtotal = Column(money(), nullable = False)
    discount = Column(money(), nullable = False, default = 0)
    total = Column(money(), nullable = False)
    card_number = Column(String(20), nullable = True)
    notes = Column(Text, nullable = True)
    created_by = user()
    created_at = created_stamp()
    cancelled_at = Column(DateTime(timezone = True), nullable = True)
    cancelled_by = user()
    replaces_sale_id = parent('billing_sales', nullable = True, unique = True)

    customer = relationship('Customer', back_populates = 'sales')
    replaces = relationship('Sale', remote_side = [id], foreign_keys = [replaces_sale_id],
                            back_populates = 'replaced_by')
    replaced_by = relationship('Sale', foreign_keys = [replaces_sale_id],
                               back_populates = 'replaces', uselist = False)
    lines = relationship('SaleLine', back_populates = 'sale', cascade = 'all, delete-orphan')
    payments = relationship('SalePayment', back_populates = 'sale',
                            cascade = 'all, delete-orphan')
    invoice = relationship('Invoice', back_populates = 'sale', uselist = False)
    credit_notes = relationship('CreditNote', back_populates = 'sale')
    receivable = relationship('Receivable', back_populates = 'sale', uselist = False)


class SaleLine(Base):  # pylint: disable=too-few-public-methods
    '''
        A product sold, with its name and amounts as issued.
    '''
    __tablename__ = 'billing_sale_lines'
    __table_args__ = (CheckConstraint('quantity > 0', name = 'ck_billing_sale_line_quantity'),)

    id = Column(Integer, primary_key = True, index = True)
    sale_id = parent('billing_sales', cascade = True)
    product_id = parent('billing_products')
    description = Column(String(200), nullable = False)
    quantity = Column(units(), nullable = False)
    subtotal = Column(money(), nullable = False)
    discount = Column(money(), nullable = False, default = 0)
    total = Column(money(), nullable = False)
    created_at = created_stamp()

    sale = relationship('Sale', back_populates = 'lines')
    allocations = relationship('SaleAllocation', back_populates = 'sale_line',
                               cascade = 'all, delete-orphan')


class SaleAllocation(Base):  # pylint: disable=too-few-public-methods
    '''
        Which units of a line left which lot: its movement on the stock card,
        at the price of that moment. The quantity is the movement's.
    '''
    __tablename__ = 'billing_sale_allocations'

    id = Column(Integer, primary_key = True, index = True)
    sale_line_id = parent('billing_sale_lines', cascade = True)
    movement_id = parent('billing_inventory_movements', unique = True)
    unit_price = Column(money(), nullable = False)
    created_at = created_stamp()

    sale_line = relationship('SaleLine', back_populates = 'allocations')
    movement = relationship('InventoryMovement')


class SalePayment(Base):  # pylint: disable=too-few-public-methods
    '''
        A part of how a sale was paid. The part on credit is a CREDIT
        payment, and its account receivable hangs from the sale.
    '''
    __tablename__ = 'billing_sale_payments'
    __table_args__ = (CheckConstraint('amount > 0', name = 'ck_billing_sale_payment_amount'),)

    id = Column(Integer, primary_key = True, index = True)
    sale_id = parent('billing_sales', cascade = True)
    method = Column(enum_of(PaymentMethod), nullable = False)
    amount = Column(money(), nullable = False)
    created_at = created_stamp()

    sale = relationship('Sale', back_populates = 'payments')


class Invoice(Base):  # pylint: disable=too-few-public-methods
    '''
        The invoice of a sale. Its CUFD gives its address and control code;
        its point of sale is the sale's. Number and CUFD are empty while it
        is PENDING. The XML is the legal document.
    '''
    __tablename__ = 'billing_invoices'

    id = Column(Integer, primary_key = True, index = True)
    sale_id = parent('billing_sales', unique = True)
    cufd_id = parent('billing_cufds', nullable = True)
    state = Column(enum_of(InvoiceState), nullable = False, default = InvoiceState.PENDING)
    number = Column(Integer, nullable = True)
    cuf = Column(String(120), nullable = True)
    issued_at = Column(DateTime(timezone = True), nullable = True)
    emission_type = Column(Integer, nullable = True)
    legend = Column(Text, nullable = True)
    buyer_name = Column(String(200), nullable = True)
    buyer_document = Column(String(40), nullable = True)
    buyer_document_type = Column(Integer, nullable = True)
    reception_code = Column(String(60), nullable = True)
    siat_state = Column(String(20), nullable = True)
    xml = Column(Text, nullable = True)
    package_id = parent('billing_siat_packages', nullable = True)
    manual_contingency_id = parent('billing_manual_contingencies', nullable = True)
    emailed_at = Column(DateTime(timezone = True), nullable = True)
    cancellation_reason = Column(Integer, nullable = True)
    cancelled_at_sin = Column(Boolean, nullable = False, default = False)
    reverted_at = Column(DateTime(timezone = True), nullable = True)
    reverted_by = user()
    created_at = created_stamp()

    sale = relationship('Sale', back_populates = 'invoice')
    cufd = relationship('Cufd')
    package = relationship('SiatPackage', back_populates = 'invoices')
    manual_contingency = relationship('ManualContingency', back_populates = 'invoices')
    messages = relationship('InvoiceMessage', back_populates = 'invoice',
                            cascade = 'all, delete-orphan')


class InvoiceMessage(Base):  # pylint: disable=too-few-public-methods
    '''
        What the SIN answered when it refused or observed an invoice,
        verbatim.
    '''
    __tablename__ = 'billing_invoice_messages'

    id = Column(Integer, primary_key = True, index = True)
    invoice_id = parent('billing_invoices', cascade = True)
    kind = Column(enum_of(SiatMessageKind), nullable = False)
    message = Column(Text, nullable = False)
    created_at = created_stamp()

    invoice = relationship('Invoice', back_populates = 'messages')


class CreditNote(Base):  # pylint: disable=too-few-public-methods
    '''
        A Nota de Crédito-Débito: part of an invoiced sale coming back. Same
        cycle as an invoice; the cash refunded leaves the till it points to.
    '''
    __tablename__ = 'billing_credit_notes'

    id = Column(Integer, primary_key = True, index = True)
    sale_id = parent('billing_sales')
    point_of_sale_id = parent('billing_points_of_sale')
    cufd_id = parent('billing_cufds', nullable = True)
    cash_session_id = parent('billing_cash_sessions', nullable = True)
    state = Column(enum_of(InvoiceState), nullable = False, default = InvoiceState.PENDING)
    number = Column(Integer, nullable = True)
    cuf = Column(String(120), nullable = True)
    issued_at = Column(DateTime(timezone = True), nullable = True)
    amount_returned = Column(money(), nullable = False)
    tax_credit = Column(money(), nullable = False)
    reception_code = Column(String(60), nullable = True)
    siat_state = Column(String(20), nullable = True)
    xml = Column(Text, nullable = True)
    emailed_at = Column(DateTime(timezone = True), nullable = True)
    cancellation_reason = Column(Integer, nullable = True)
    cancelled_at = Column(DateTime(timezone = True), nullable = True)
    cancelled_by = user()
    reverted_at = Column(DateTime(timezone = True), nullable = True)
    reverted_by = user()
    created_by = user()
    created_at = created_stamp()

    sale = relationship('Sale', back_populates = 'credit_notes')
    cufd = relationship('Cufd')
    lines = relationship('CreditNoteLine', back_populates = 'credit_note',
                         cascade = 'all, delete-orphan')
    refunds = relationship('CreditNoteRefund', back_populates = 'credit_note',
                           cascade = 'all, delete-orphan')
    messages = relationship('CreditNoteMessage', back_populates = 'credit_note',
                            cascade = 'all, delete-orphan')


class CreditNoteMessage(Base):  # pylint: disable=too-few-public-methods
    '''
        What the SIN answered when it refused a credit note, verbatim.
    '''
    __tablename__ = 'billing_credit_note_messages'

    id = Column(Integer, primary_key = True, index = True)
    credit_note_id = parent('billing_credit_notes', cascade = True)
    kind = Column(enum_of(SiatMessageKind), nullable = False)
    message = Column(Text, nullable = False)
    created_at = created_stamp()

    credit_note = relationship('CreditNote', back_populates = 'messages')


class CreditNoteLine(Base):  # pylint: disable=too-few-public-methods
    '''
        A line of the sale coming back, with its amounts as issued.
    '''
    __tablename__ = 'billing_credit_note_lines'
    __table_args__ = (CheckConstraint('quantity > 0',
                                      name = 'ck_billing_credit_note_line_quantity'),)

    id = Column(Integer, primary_key = True, index = True)
    credit_note_id = parent('billing_credit_notes', cascade = True)
    sale_line_id = parent('billing_sale_lines')
    quantity = Column(units(), nullable = False)
    discount = Column(money(), nullable = False, default = 0)
    total = Column(money(), nullable = False)
    created_at = created_stamp()

    credit_note = relationship('CreditNote', back_populates = 'lines')
    allocations = relationship('CreditNoteAllocation', back_populates = 'credit_note_line',
                               cascade = 'all, delete-orphan')


class CreditNoteAllocation(Base):  # pylint: disable=too-few-public-methods
    '''
        Units going back to the lot they left: the allocation of the sale
        and the movement they enter with.
    '''
    __tablename__ = 'billing_credit_note_allocations'

    id = Column(Integer, primary_key = True, index = True)
    credit_note_line_id = parent('billing_credit_note_lines', cascade = True)
    sale_allocation_id = parent('billing_sale_allocations')
    movement_id = parent('billing_inventory_movements', unique = True)
    created_at = created_stamp()

    credit_note_line = relationship('CreditNoteLine', back_populates = 'allocations')
    sale_allocation = relationship('SaleAllocation')
    movement = relationship('InventoryMovement')


class CreditNoteRefund(Base):  # pylint: disable=too-few-public-methods
    '''
        How the money of a credit note went back to the buyer.
    '''
    __tablename__ = 'billing_credit_note_refunds'
    __table_args__ = (CheckConstraint('amount > 0', name = 'ck_billing_refund_amount'),)

    id = Column(Integer, primary_key = True, index = True)
    credit_note_id = parent('billing_credit_notes', cascade = True)
    method = Column(enum_of(PaymentMethod), nullable = False)
    amount = Column(money(), nullable = False)
    created_at = created_stamp()

    credit_note = relationship('CreditNote', back_populates = 'refunds')
