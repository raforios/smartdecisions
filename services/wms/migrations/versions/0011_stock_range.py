# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The stock each product is kept between (Rafael, 19-nov-2026): VENDER's
    catalog brings its minimum and maximum, in units.

    Revision: 0011_stock_range, after 0010_vender_contract.
'''
from alembic import op
import sqlalchemy as sa

revision = '0011_stock_range'
down_revision = '0010_vender_contract'
branch_labels = None
depends_on = None

COLUMNS = ('stock_min_uni', 'stock_max_uni')


def upgrade() -> None:
    '''
        The two columns, empty for the products already recorded.
    '''
    present = {column['name'] for column in sa.inspect(op.get_bind()).get_columns('wms_products')}
    for name in COLUMNS:
        if name not in present:
            op.add_column('wms_products', sa.Column(name, sa.Numeric(14, 3), nullable = True))


def downgrade() -> None:
    '''
        Away with the two columns.
    '''
    for name in COLUMNS:
        op.drop_column('wms_products', name)
