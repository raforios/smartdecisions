# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    What two revisions added after a database had already gone through
    them: the products' codes of 0017 (the table is created when it is
    missing) and the DOCUMENT_MISMATCH reason of 0016.

    Revision: 0021_product_codes, after 0020_warehouse_openings.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0021_product_codes'
down_revision = '0020_warehouse_openings'
branch_labels = None
depends_on = None

CODES = 'wms_product_codes'


def upgrade() -> None:
    '''
        The products' codes table, when the database lacks it, and the
        reason for a resend that is another document.
    '''
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TYPE wms_inbound_error ADD VALUE IF NOT EXISTS 'DOCUMENT_MISMATCH'")
    if CODES not in sa.inspect(bind).get_table_names():
        Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[CODES]])


def downgrade() -> None:
    '''
        Nothing: 0017 keeps the table for the databases it created it in,
        and PostgreSQL cannot drop an enum value.
    '''
