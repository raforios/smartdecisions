# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    A warehouse is being built or in use (Rafael, 14-nov-2026): while being
    built it is deleted at once with everything inside; in use, it is not.
    Every warehouse already drawn starts as being built: all of them hold
    test data.

    Revision: 0004_warehouse_status, after 0003_outbound.
'''
from alembic import op
import sqlalchemy as sa

revision = '0004_warehouse_status'
down_revision = '0003_outbound'
branch_labels = None
depends_on = None

STATUS = sa.Enum('BUILDING', 'IN_USE', name = 'wms_warehouse_status')


def upgrade() -> None:
    '''
        Adds the status, BUILDING for every warehouse.
    '''
    bind = op.get_bind()
    if 'status' in {column['name'] for column in sa.inspect(bind).get_columns('wms_warehouses')}:
        return
    STATUS.create(bind, checkfirst = True)
    op.add_column('wms_warehouses', sa.Column('status', STATUS, nullable = False,
                                              server_default = 'BUILDING'))


def downgrade() -> None:
    '''
        Drops the status.
    '''
    op.drop_column('wms_warehouses', 'status')
    STATUS.drop(op.get_bind(), checkfirst = True)
