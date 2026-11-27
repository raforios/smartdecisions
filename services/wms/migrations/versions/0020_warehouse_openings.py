# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The doors and windows on a warehouse's walls: their table, their copy in
    the layout's versions, and the change kind that names them.

    Revision: 0020_warehouse_openings, after 0019_receipt_replacements.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0020_warehouse_openings'
down_revision = '0019_receipt_replacements'
branch_labels = None
depends_on = None

TABLES = ('wms_openings', 'wms_version_openings')


def upgrade() -> None:
    '''
        The change kind added and the opening tables created (with their
        kind type).
    '''
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TYPE wms_layout_item ADD VALUE IF NOT EXISTS 'OPENING'")
    missing = [Base.metadata.tables[name] for name in TABLES
               if name not in sa.inspect(bind).get_table_names()]
    if missing:
        Base.metadata.create_all(bind = bind, tables = missing)


def downgrade() -> None:
    '''
        The opening tables away; the change kind stays in its type
        (PostgreSQL cannot drop an enum value) and so does the kind type.
    '''
    op.drop_table('wms_version_openings')
    op.drop_table('wms_openings')
