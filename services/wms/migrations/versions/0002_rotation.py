# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Aisles and elements turn to any angle (daily of 13-nov-2026): each keeps
    its rotation in degrees around its own centre, in the layout and in the
    copies of its history.

    Revision: 0002_rotation, after 0001_baseline.
'''
from alembic import op
import sqlalchemy as sa

revision = '0002_rotation'
down_revision = '0001_baseline'
branch_labels = None
depends_on = None

TABLES = ('wms_aisles', 'wms_elements', 'wms_version_aisles', 'wms_version_elements')


def upgrade() -> None:
    '''
        Adds the rotation, 0 for everything already drawn.
    '''
    columns = {table: {column['name'] for column in sa.inspect(op.get_bind()).get_columns(table)}
               for table in TABLES}
    for table in TABLES:
        if 'rotation_deg' not in columns[table]:
            op.add_column(table, sa.Column('rotation_deg', sa.Numeric(7, 3), nullable = False,
                                           server_default = '0'))


def downgrade() -> None:
    '''
        Drops the rotation.
    '''
    for table in TABLES:
        op.drop_column(table, 'rotation_deg')
