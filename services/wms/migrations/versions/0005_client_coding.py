# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Each client codes its locations (Rafael, 14-nov-2026): a warehouse's code
    is written by the client, unique among the warehouses that stand in the
    facility, so deleting A1 frees A1; the prefixes of aisles and levels and
    the separator are the client's coding; the movements of a warehouse that
    goes back to being built are archived. The warehouses drawn so far keep
    the code they had (A and their number).

    Revision: 0005_client_coding, after 0004_warehouse_status.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0005_client_coding'
down_revision = '0004_warehouse_status'
branch_labels = None
depends_on = None

TABLES = ('wms_codings', 'wms_archived_movements')
INDEX = 'uq_wms_warehouses_active_code'
# SQLite keeps the old constraint without a name: the convention gives it one to drop it by.
CONVENTION = {'uq': 'uq_%(table_name)s_%(column_0_name)s'}
UNNAMED = 'uq_wms_warehouses_facility_id'


def _number_to_code(
    table: str,
    unique: list[str] | None = None
) -> None:
    '''
        Replaces a table's warehouse number by its code, `A` and the number,
        dropping first the unique constraint over the number.

        Args:
            table (str): The table.
            unique (list[str] | None): The columns of the constraint to drop, if any.
    '''
    inspector = sa.inspect(op.get_bind())
    if 'code' in {column['name'] for column in inspector.get_columns(table)}:
        return
    old = [constraint['name'] or UNNAMED for constraint in inspector.get_unique_constraints(table)
           if constraint['column_names'] == unique]
    op.add_column(table, sa.Column('code', sa.String(10), nullable = True))
    rows = sa.table(table, sa.column('code', sa.String), sa.column('number', sa.Integer))
    op.execute(rows.update().values(code = sa.literal('A') + sa.cast(rows.c.number, sa.String)))
    with op.batch_alter_table(table, naming_convention = CONVENTION) as batch:
        for name in old:
            batch.drop_constraint(name, type_ = 'unique')
        batch.alter_column('code', existing_type = sa.String(10), nullable = False)
        batch.drop_column('number')


def upgrade() -> None:
    '''
        The codes in place of the numbers, the unique index over the warehouses
        that stand, and the coding and archive tables.
    '''
    _number_to_code('wms_warehouses', ['facility_id', 'number'])
    _number_to_code('wms_version_warehouses')
    bind = op.get_bind()
    if INDEX not in {index['name'] for index in sa.inspect(bind).get_indexes('wms_warehouses')}:
        op.create_index(INDEX, 'wms_warehouses', ['facility_id', 'code'], unique = True,
                        postgresql_where = sa.text('is_active'),
                        sqlite_where = sa.text('is_active'))
    Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[name] for name in TABLES])


def downgrade() -> None:
    '''
        Not supported: a code the client wrote has no number to go back to.
    '''
    raise NotImplementedError('0005_client_coding cannot be undone.')
