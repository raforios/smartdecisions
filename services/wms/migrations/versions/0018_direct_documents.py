# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Direct receipts and orders: the warehouse registers them when VENDER
    cannot be reached, and they wait without VENDER's id until VENDER
    reads them and confirms each with its own.

    Revision: 0018_direct_documents, after 0017_initial_load.
'''
from alembic import op
import sqlalchemy as sa

revision = '0018_direct_documents'
down_revision = '0017_initial_load'
branch_labels = None
depends_on = None

DOCUMENTS = ('wms_inbound_requests', 'wms_outbound_orders')


def upgrade() -> None:
    '''
        The mark of a direct document on receipts and orders.
    '''
    bind = op.get_bind()
    for table in DOCUMENTS:
        present = {column['name'] for column in sa.inspect(bind).get_columns(table)}
        if 'direct' not in present:
            op.add_column(table, sa.Column('direct', sa.Boolean(), nullable = False,
                                           server_default = sa.false()))


def downgrade() -> None:
    '''
        Back without direct documents.
    '''
    for table in DOCUMENTS:
        op.drop_column(table, 'direct')
