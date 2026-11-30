# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    What the walk of an initial load registered by mistake is taken back
    with an ADJUST out of the same location that names the FOUND movement
    it corrects.

    Revision: 0022_found_taken_back, after 0021_product_codes.
'''
from alembic import op
import sqlalchemy as sa

revision = '0022_found_taken_back'
down_revision = '0021_product_codes'
branch_labels = None
depends_on = None

MOVEMENTS = 'wms_movements'


def upgrade() -> None:
    '''
        The movement an ADJUST takes back, indexed.
    '''
    present = {column['name'] for column in sa.inspect(op.get_bind()).get_columns(MOVEMENTS)}
    if 'reverses_id' not in present:
        op.add_column(MOVEMENTS, sa.Column('reverses_id', sa.Integer(),
                                           sa.ForeignKey(f'{MOVEMENTS}.id'), nullable = True))
        op.create_index('ix_wms_movements_reverses_id', MOVEMENTS, ['reverses_id'])


def downgrade() -> None:
    '''
        Back without taking back what the walk registered.
    '''
    op.drop_index('ix_wms_movements_reverses_id', table_name = MOVEMENTS)
    op.drop_column(MOVEMENTS, 'reverses_id')
