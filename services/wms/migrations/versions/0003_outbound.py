# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Dispatch orders (13-nov-2026): the orders, their lines and what is set
    aside for each line; each pick says which reservation it took.

    Revision: 0003_outbound, after 0002_rotation.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0003_outbound'
down_revision = '0002_rotation'
branch_labels = None
depends_on = None

TABLES = ('wms_outbound_orders', 'wms_outbound_lines', 'wms_outbound_reservations')


def upgrade() -> None:
    '''
        Creates the three tables from the models and points the movements to
        their reservation.
    '''
    bind = op.get_bind()
    Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[name] for name in TABLES])
    columns = {column['name'] for column in sa.inspect(bind).get_columns('wms_movements')}
    if 'reservation_id' not in columns:
        op.add_column('wms_movements', sa.Column(
            'reservation_id', sa.Integer,
            sa.ForeignKey('wms_outbound_reservations.id'), nullable = True))
        op.create_index('ix_wms_movements_reservation_id', 'wms_movements', ['reservation_id'])


def downgrade() -> None:
    '''
        Drops the reservation of the movements and the three tables.
    '''
    op.drop_index('ix_wms_movements_reservation_id', 'wms_movements')
    op.drop_column('wms_movements', 'reservation_id')
    for name in reversed(TABLES):
        op.drop_table(name)
