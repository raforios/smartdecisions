'''
    Billing Models: the shop and where it invoices from.

    The shop is the root of BILLING's relational model
    (docs/billing/modelo_datos_tecnico.md): its owner — the `client` of the
    token — is stored once, here, and every first-level table points to the
    shop. A request resolves its shop first and every query goes through it.

    The rest of the model lives in its complements: catalogue, inventory,
    sales, cash and SIAT.
'''
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint
)
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.billing_columns import USER_LENGTH, created_stamp, enum_of, parent, user
from schemas.billing import ParameterType, TicketWidth
from schemas.billing_siat import InvoiceModality


class Shop(Base):  # pylint: disable=too-few-public-methods
    '''
        A shop: its own data and the parameters it chooses. The numbering of
        its notes, purchases, orders and expense vouchers is taken by locking
        this row, so two tills never take the same number.
    '''
    __tablename__ = 'billing_shops'

    id = Column(Integer, primary_key = True, index = True)
    owner = Column(String(USER_LENGTH), nullable = False, unique = True)
    trade_name = Column(String(200), nullable = False)
    sale_series = Column(String(10), nullable = False)
    last_sale_number = Column(Integer, nullable = False, default = 0)
    purchase_series = Column(String(10), nullable = False)
    last_purchase_number = Column(Integer, nullable = False, default = 0)
    order_series = Column(String(10), nullable = False)
    last_order_number = Column(Integer, nullable = False, default = 0)
    expense_series = Column(String(10), nullable = False)
    last_expense_number = Column(Integer, nullable = False, default = 0)
    discounts_enabled = Column(Boolean, nullable = False, default = False)
    send_to_smartdecisions = Column(Boolean, nullable = False, default = False)
    cash_alert_time = Column(Time, nullable = True)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)
    updated_by = user()

    invoice_settings = relationship('InvoiceSettings', back_populates = 'shop',
                                    uselist = False)
    branches = relationship('Branch', back_populates = 'shop')


class InvoiceSettings(Base):  # pylint: disable=too-few-public-methods
    '''
        How the shop invoices: whether it may, its modality, the NIT and
        business name the invoice carries, whether it demands a buyer and its
        ticket. Whether a given sale is invoiced is the buyer's choice.
    '''
    __tablename__ = 'billing_invoice_settings'

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops', unique = True)
    invoicing_enabled = Column(Boolean, nullable = False, default = False)
    modality = Column(enum_of(InvoiceModality), nullable = True)
    nit = Column(String(20), nullable = True)
    business_name = Column(String(200), nullable = True)
    buyer_required = Column(Boolean, nullable = False, default = False)
    ticket_width = Column(enum_of(TicketWidth), nullable = False, default = TicketWidth.MM_80)
    ticket_footer = Column(Text, nullable = True)
    created_at = created_stamp()
    updated_at = Column(DateTime(timezone = True), nullable = True)
    updated_by = user()

    shop = relationship('Shop', back_populates = 'invoice_settings')


class Branch(Base):  # pylint: disable=too-few-public-methods
    '''
        A branch of the shop, with its own inventory. `sin_code` is the
        number the SIN gives it: 0 is the head office.
    '''
    __tablename__ = 'billing_branches'
    __table_args__ = (UniqueConstraint('shop_id', 'sin_code'),)

    id = Column(Integer, primary_key = True, index = True)
    shop_id = parent('billing_shops')
    sin_code = Column(Integer, nullable = False)
    name = Column(String(120), nullable = False)
    address = Column(String(300), nullable = True)
    municipality = Column(String(120), nullable = True)
    phone = Column(String(40), nullable = True)
    is_active = Column(Boolean, nullable = False, default = True)
    created_at = created_stamp()

    shop = relationship('Shop', back_populates = 'branches')
    points_of_sale = relationship('PointOfSale', back_populates = 'branch')


class PointOfSale(Base):  # pylint: disable=too-few-public-methods
    '''
        A point of sale of a branch: what the SIN assigns it (the CUIS, the
        numbering of its invoices and credit notes) and nothing else.
        `sin_code` 0 means the branch has no separate point of sale.
    '''
    __tablename__ = 'billing_points_of_sale'
    __table_args__ = (UniqueConstraint('branch_id', 'sin_code'),)

    id = Column(Integer, primary_key = True, index = True)
    branch_id = parent('billing_branches')
    sin_code = Column(Integer, nullable = False)
    is_active = Column(Boolean, nullable = False, default = True)
    cuis = Column(String(60), nullable = True)
    cuis_valid_until = Column(DateTime(timezone = True), nullable = True)
    last_invoice_number = Column(Integer, nullable = False, default = 0)
    last_credit_note_number = Column(Integer, nullable = False, default = 0)
    created_at = created_stamp()

    branch = relationship('Branch', back_populates = 'points_of_sale')
    cufds = relationship('Cufd', back_populates = 'point_of_sale')


class Cufd(Base):  # pylint: disable=too-few-public-methods
    '''
        One CUFD the SIN gave a point of sale. The one in force is the last
        one not expired; the replaced ones stay, because a paper invoice is
        transcribed with the CUFD in force when its contingency began.
    '''
    __tablename__ = 'billing_cufds'

    id = Column(Integer, primary_key = True, index = True)
    point_of_sale_id = parent('billing_points_of_sale')
    code = Column(String(120), nullable = False)
    control_code = Column(String(60), nullable = False)
    address = Column(String(300), nullable = False)
    valid_until = Column(DateTime(timezone = True), nullable = False, index = True)
    created_at = created_stamp()

    point_of_sale = relationship('PointOfSale', back_populates = 'cufds')


class Parameter(Base):  # pylint: disable=too-few-public-methods
    '''
        One of BILLING's business values (docs/parametros.md), the same for
        every shop. It belongs to the service, not to a shop: it has no
        relation on purpose.
    '''
    __tablename__ = 'billing_parameters'

    id = Column(Integer, primary_key = True, index = True)
    code = Column(String(120), nullable = False, unique = True)
    value_type = Column(enum_of(ParameterType), nullable = False)
    value = Column(Text, nullable = False)
    description = Column(Text, nullable = True)
    created_at = created_stamp()


# The complements register their tables on import: every table of the model
# exists once this module is loaded, whichever of them a caller imports.
# pylint: disable=wrong-import-position,cyclic-import,unused-import,ungrouped-imports
from models import billing_cash, billing_catalog, billing_inventory, billing_sales, billing_siat
# pylint: enable=wrong-import-position,cyclic-import,unused-import,ungrouped-imports

MODEL_TABLES = [table for table in Base.metadata.sorted_tables
                if table.name.startswith('billing_')]
