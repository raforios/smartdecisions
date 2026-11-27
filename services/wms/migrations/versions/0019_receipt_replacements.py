# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    A receipt VENDER resends with other quantities waits as a replacement
    until the warehouse confirms it: its tables, and the reasons for one
    waiting and one refused.

    Revision: 0019_receipt_replacements, after 0018_direct_documents.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0019_receipt_replacements'
down_revision = '0018_direct_documents'
branch_labels = None
depends_on = None

TABLES = ('wms_receipt_replacements', 'wms_receipt_replacement_lines')
REASONS = ('CONFIRMATION_REQUIRED', 'REPLACEMENT_REFUSED')


def upgrade() -> None:
    '''
        The reasons added and the replacement tables created.
    '''
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for reason in REASONS:
            op.execute(f"ALTER TYPE wms_inbound_error ADD VALUE IF NOT EXISTS '{reason}'")
    missing = [Base.metadata.tables[name] for name in TABLES
               if name not in sa.inspect(bind).get_table_names()]
    if missing:
        Base.metadata.create_all(bind = bind, tables = missing)


def downgrade() -> None:
    '''
        The replacement tables away; the reasons stay in the type
        (PostgreSQL cannot drop an enum value) and so does the status type.
    '''
    for name in reversed(TABLES):
        op.drop_table(name)
