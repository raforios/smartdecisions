# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    A receipt or an order waits for its warehouse: each keeps VENDER's
    warehouse it names, and the warehouse of the layout only once it ran
    there. A warehouse code VENDER never sent is refused as not found.

    Revision: 0014_documents_wait, after 0013_refusal_reason.
'''
from alembic import op
import sqlalchemy as sa

revision = '0014_documents_wait'
down_revision = '0013_refusal_reason'
branch_labels = None
depends_on = None

COLUMN = 'vender_warehouse_id'
# Per table, how its documents get VENDER's warehouse from the one they went to.
FILL = {
    'wms_inbound_requests': ('UPDATE wms_inbound_requests r SET vender_warehouse_id = '
                             'w.vender_warehouse_id FROM wms_warehouses w '
                             'WHERE w.id = r.warehouse_id'),
    'wms_outbound_orders': ('UPDATE wms_outbound_orders o SET vender_warehouse_id = '
                            'w.vender_warehouse_id FROM wms_warehouses w '
                            'WHERE w.id = o.warehouse_id'),
}


def upgrade() -> None:
    '''
        VENDER's warehouse of each document, from the warehouse it went to,
        the warehouse left optional, and the reason renamed.
    '''
    bind = op.get_bind()
    for table, fill in FILL.items():
        present = {column['name'] for column in sa.inspect(bind).get_columns(table)}
        if COLUMN not in present:
            op.add_column(table, sa.Column(COLUMN, sa.Integer(), nullable = True))
            op.execute(sa.text(fill))
            op.alter_column(table, COLUMN, nullable = False)
            op.create_foreign_key(f'fk_{table}_{COLUMN}', table, 'wms_vender_warehouses',
                                  [COLUMN], ['id'])
            op.create_index(f'ix_{table}_{COLUMN}', table, [COLUMN])
            op.alter_column(table, 'warehouse_id', nullable = True)
    # The reasons are a PostgreSQL ENUM; elsewhere they are plain text.
    if bind.dialect.name != 'postgresql':
        return
    labels = {row[0] for row in bind.execute(sa.text(
        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'wms_inbound_error'"))}
    if 'WAREHOUSE_NOT_MATCHED' in labels:
        op.execute("ALTER TYPE wms_inbound_error RENAME VALUE 'WAREHOUSE_NOT_MATCHED' "
                   "TO 'WAREHOUSE_NOT_FOUND'")


def downgrade() -> None:
    '''
        Back to a warehouse of the layout for every document.
    '''
    op.execute("ALTER TYPE wms_inbound_error RENAME VALUE 'WAREHOUSE_NOT_FOUND' "
               "TO 'WAREHOUSE_NOT_MATCHED'")
    for table in FILL:
        op.alter_column(table, 'warehouse_id', nullable = False)
        op.drop_index(f'ix_{table}_{COLUMN}', table)
        op.drop_constraint(f'fk_{table}_{COLUMN}', table, type_ = 'foreignkey')
        op.drop_column(table, COLUMN)
