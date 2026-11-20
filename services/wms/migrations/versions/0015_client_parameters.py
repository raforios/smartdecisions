# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The values a client gives a parameter in place of the shared one, from
    the model: the portal's brand of the companies that come through VENDER.

    Revision: 0015_client_parameters, after 0014_documents_wait.
'''
from alembic import op
import sqlalchemy as sa

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0015_client_parameters'
down_revision = '0014_documents_wait'
branch_labels = None
depends_on = None

TABLE = 'wms_client_parameters'


def upgrade() -> None:
    '''
        The table, when it is not there yet.
    '''
    bind = op.get_bind()
    if TABLE not in sa.inspect(bind).get_table_names():
        Base.metadata.create_all(bind = bind, tables = [Base.metadata.tables[TABLE]])


def downgrade() -> None:
    '''
        Away with the table, when it is there: the same check as on the way up.
    '''
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
