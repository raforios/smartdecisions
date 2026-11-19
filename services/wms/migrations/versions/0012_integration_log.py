# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The product's name, when the catalog gives it, and the record of what
    VENDER sends: each message and the items it set aside.

    Revision: 0012_integration_log, after 0011_stock_range.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0012_integration_log'
down_revision = '0011_stock_range'
branch_labels = None
depends_on = None

TABLES = ('wms_integration_messages', 'wms_integration_issues')


def upgrade() -> None:
    '''
        The name column, empty for the products already recorded, and the
        two tables from the models.
    '''
    bind = op.get_bind()
    present = {column['name'] for column in sa.inspect(bind).get_columns('wms_products')}
    if 'name' not in present:
        op.add_column('wms_products', sa.Column('name', sa.String(160), nullable = True))
    Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[name] for name in TABLES])


def downgrade() -> None:
    '''
        Away with the two tables and the name column.
    '''
    for name in reversed(TABLES):
        op.drop_table(name)
    op.drop_column('wms_products', 'name')
