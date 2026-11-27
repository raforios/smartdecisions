# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    VENDER's id of each receipt and order, in place of the idempotency key
    and the hash: unique per kind of document, it tells a resend from a new
    one. The keys already recorded become the id. A receipt's line may end
    with nothing when a resend leaves it out. The inconsistencies (a resend
    the WMS did not apply) get their tables, and the reasons for a resend
    are added.

    Revision: 0016_document_id, after 0015_client_parameters.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0016_document_id'
down_revision = '0015_client_parameters'
branch_labels = None
depends_on = None

DOCUMENTS = ('wms_inbound_requests', 'wms_outbound_orders')
DISCREPANCY_TABLES = ('wms_discrepancies', 'wms_discrepancy_lines')
REASONS = ('RESENT_WITH_DIFFERENCES', 'STOCK_ALREADY_TAKEN', 'DOCUMENT_MISMATCH')
LINE_CHECK = 'ck_wms_inbound_quantity'


def _unique_on(
    bind: sa.engine.Connection,
    table: str,
    column: str
) -> str | None:
    '''
        The name of a table's unique constraint that holds a column, if any.

        Args:
            bind (Connection): The migration's connection.
            table (str): The table.
            column (str): The column.
    '''
    return next((one['name'] for one in sa.inspect(bind).get_unique_constraints(table)
                 if column in one['column_names']), None)


def upgrade() -> None:
    '''
        The id from the key, the key and the hash away, the line's check
        relaxed, the reasons and the inconsistency tables added.
    '''
    bind = op.get_bind()
    postgres = bind.dialect.name == 'postgresql'
    for table in DOCUMENTS:
        present = {column['name'] for column in sa.inspect(bind).get_columns(table)}
        if 'idempotency_key' not in present:
            continue
        op.add_column(table, sa.Column('vender_id', sa.String(60), nullable = True))
        op.execute(sa.text(f'UPDATE {table} SET vender_id = idempotency_key'))
        old_unique = _unique_on(bind, table, 'idempotency_key')
        with op.batch_alter_table(table) as batch:
            if old_unique:
                batch.drop_constraint(old_unique, type_ = 'unique')
            batch.drop_column('idempotency_key')
            batch.drop_column('request_hash')
            batch.create_unique_constraint(f'uq_{table}_client_vender_id',
                                           ['client', 'vender_id'])
        if postgres and table == 'wms_inbound_requests':
            op.execute(f'ALTER TABLE wms_inbound_lines DROP CONSTRAINT IF EXISTS {LINE_CHECK}')
            op.create_check_constraint(LINE_CHECK, 'wms_inbound_lines',
                                       'units >= 0 AND packages >= 0')
    if postgres:
        for reason in REASONS:
            op.execute(f"ALTER TYPE wms_inbound_error ADD VALUE IF NOT EXISTS '{reason}'")
    missing = [Base.metadata.tables[name] for name in DISCREPANCY_TABLES
               if name not in sa.inspect(bind).get_table_names()]
    if missing:
        Base.metadata.create_all(bind = bind, tables = missing)


def downgrade() -> None:
    '''
        The inconsistency tables away and the key back, from the id; the
        hash returns empty and the reasons stay in the type (PostgreSQL
        cannot drop an enum value).
    '''
    for name in reversed(DISCREPANCY_TABLES):
        op.drop_table(name)
    for table in DOCUMENTS:
        op.add_column(table, sa.Column('idempotency_key', sa.String(120), nullable = True))
        op.add_column(table, sa.Column('request_hash', sa.String(64), nullable = False,
                                       server_default = ''))
        op.execute(sa.text(f'UPDATE {table} SET idempotency_key = vender_id'))
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f'uq_{table}_client_vender_id', type_ = 'unique')
            batch.drop_column('vender_id')
            batch.create_unique_constraint(f'uq_{table}_client_idempotency_key',
                                           ['client', 'idempotency_key'])
