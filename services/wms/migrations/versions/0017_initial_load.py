# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The initial load of a warehouse that already works: a receipt VENDER
    marks as such waits «to place» until the walk finds it (the FOUND
    movements), and an order may take out what is not found yet, with no
    location, from the line of the initial load it came from. The walk
    reads products by their codes: besides VENDER's barcode, the client's,
    per presentation and kind.

    Revision: 0017_initial_load, after 0016_document_id.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0017_initial_load'
down_revision = '0016_document_id'
branch_labels = None
depends_on = None

RESERVATIONS = 'wms_outbound_reservations'
SOURCE_CHECK = 'ck_wms_reservation_source'
CODES = 'wms_product_codes'


def upgrade() -> None:
    '''
        The mark on the receipts, the reservation's source, the FOUND kind
        and the products' codes.
    '''
    bind = op.get_bind()
    if CODES not in sa.inspect(bind).get_table_names():
        Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[CODES]])
    present = {column['name'] for column in sa.inspect(bind).get_columns('wms_inbound_requests')}
    if 'initial_load' not in present:
        op.add_column('wms_inbound_requests', sa.Column(
            'initial_load', sa.Boolean(), nullable = False, server_default = sa.false()))
    present = {column['name'] for column in sa.inspect(bind).get_columns(RESERVATIONS)}
    if 'source_line_id' not in present:
        with op.batch_alter_table(RESERVATIONS) as batch:
            batch.add_column(sa.Column('source_line_id', sa.Integer(), nullable = True))
            batch.create_foreign_key(f'fk_{RESERVATIONS}_source_line_id', 'wms_inbound_lines',
                                     ['source_line_id'], ['id'])
            batch.create_index(f'ix_{RESERVATIONS}_source_line_id', ['source_line_id'])
            batch.alter_column('level_id', nullable = True)
            batch.create_check_constraint(SOURCE_CHECK,
                                          '(level_id IS NULL) <> (source_line_id IS NULL)')
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TYPE wms_movement_kind ADD VALUE IF NOT EXISTS 'FOUND'")


def downgrade() -> None:
    '''
        Back without the initial load nor the codes; FOUND stays in the
        type (PostgreSQL cannot drop an enum value).
    '''
    op.drop_table(CODES)
    op.execute(sa.text(f'DELETE FROM {RESERVATIONS} WHERE level_id IS NULL'))
    with op.batch_alter_table(RESERVATIONS) as batch:
        batch.drop_constraint(SOURCE_CHECK, type_ = 'check')
        batch.alter_column('level_id', nullable = False)
        batch.drop_index(f'ix_{RESERVATIONS}_source_line_id')
        batch.drop_constraint(f'fk_{RESERVATIONS}_source_line_id', type_ = 'foreignkey')
        batch.drop_column('source_line_id')
    op.drop_column('wms_inbound_requests', 'initial_load')
