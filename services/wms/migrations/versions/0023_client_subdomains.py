# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The subdomain each company with its own is reached by, and the
    database it has of its own, if any.

    Revision: 0023_client_subdomains, after 0022_found_taken_back.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0023_client_subdomains'
down_revision = '0022_found_taken_back'
branch_labels = None
depends_on = None

SUBDOMAINS = 'wms_client_subdomains'


def upgrade() -> None:
    '''
        The companies' subdomains table, when the database lacks it.
    '''
    bind = op.get_bind()
    if SUBDOMAINS not in sa.inspect(bind).get_table_names():
        Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[SUBDOMAINS]])


def downgrade() -> None:
    '''
        Back without subdomains: every company enters by any portal.
    '''
    op.drop_table(SUBDOMAINS)
