# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The client's catalog of products (Rafael, 16-nov-2026): a product is
    withdrawn, never deleted, so what it left in stock is still dispatched.
    The products recorded so far came with receipts and stay in the catalog.
    An order none of whose lines entered is answered REJECTED.

    Revision: 0006_catalog, after 0005_client_coding.
'''
from alembic import op
import sqlalchemy as sa

revision = '0006_catalog'
down_revision = '0005_client_coding'
branch_labels = None
depends_on = None


def upgrade() -> None:
    '''
        The products' `active` flag, true for those already recorded, and
        the REJECTED state of an order in PostgreSQL's type.
    '''
    bind = op.get_bind()
    if 'active' not in {column['name'] for column in sa.inspect(bind).get_columns('wms_products')}:
        op.add_column('wms_products', sa.Column('active', sa.Boolean(), nullable = False,
                                                server_default = sa.true()))
    if bind.dialect.name == 'postgresql':
        # SQLite keeps the states as plain text; PostgreSQL's type needs the new one.
        op.execute("ALTER TYPE wms_outbound_status ADD VALUE IF NOT EXISTS 'REJECTED'")


def downgrade() -> None:
    '''
        Not supported: PostgreSQL never drops a value from an ENUM type.
    '''
    raise NotImplementedError('0006_catalog cannot be undone.')
