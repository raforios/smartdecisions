# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The contract of 18-nov-2026 with VENDER (Rafael: «será el modelo
    oficial»): suppliers and VENDER's warehouses come in; a product is of a
    supplier, with its unit and its package; receipts and orders are of a
    supplier and a warehouse, no longer of a city; their lines come in units
    and packages.

    What was recorded is test data and goes (Rafael: «se elimina, es
    información inventada»): products, lots, receipts, orders and the
    kárdex, archived movements included. The layout stays. The tables are
    made again from today's models: there is nothing left in them to carry.

    Revision: 0010_vender_contract, after 0009_no_pivot.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
# Imported for what it does: it registers every table of the model.
import models.wms  # pylint: disable=unused-import

revision = '0010_vender_contract'
down_revision = '0009_no_pivot'
branch_labels = None
depends_on = None

# Children first: each one points to those after it.
GONE = ('wms_archived_movements', 'wms_movements', 'wms_outbound_reservations',
        'wms_outbound_lines', 'wms_outbound_orders', 'wms_inbound_lines',
        'wms_inbound_requests', 'wms_lots', 'wms_product_units', 'wms_products')
# Parents first: the order to make them again.
MADE = ('wms_suppliers', 'wms_vender_warehouses', 'wms_products', 'wms_lots',
        'wms_inbound_requests', 'wms_inbound_lines', 'wms_outbound_orders', 'wms_outbound_lines',
        'wms_outbound_reservations', 'wms_movements', 'wms_archived_movements')


def upgrade() -> None:
    '''
        Away with the test data and its tables, the receipts' kind with them;
        the tables made again, and each warehouse able to be one of VENDER's.
    '''
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for name in GONE:
        if name in existing:
            op.drop_table(name)
    if bind.dialect.name == 'postgresql':
        op.execute('DROP TYPE IF EXISTS wms_inbound_kind')
    for name in MADE:
        Base.metadata.tables[name].create(bind, checkfirst = True)
    if 'vender_warehouse_id' not in {column['name'] for column in
                                     sa.inspect(bind).get_columns('wms_warehouses')}:
        with op.batch_alter_table('wms_warehouses') as table:
            table.add_column(sa.Column('vender_warehouse_id', sa.Integer(), sa.ForeignKey(
                'wms_vender_warehouses.id', name = 'fk_wms_warehouses_vender_warehouse'),
                nullable = True))
        op.create_index('uq_wms_warehouses_active_vender', 'wms_warehouses',
                        ['vender_warehouse_id'], unique = True,
                        postgresql_where = sa.text('is_active'),
                        sqlite_where = sa.text('is_active'))


def downgrade() -> None:
    '''
        Not supported: the test data it removed is gone.
    '''
    raise NotImplementedError('0010_vender_contract cannot be undone.')
