# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Who works in each facility and as what (the data model presented on
    12-nov-2026; Rafael, 16-nov-2026: «debemos crear los roles»): its person
    in charge or an operator, one facility per user at a time within each
    company.

    Revision: 0007_facility_members, after 0006_catalog.
'''
from alembic import op

from core.db_connection import Base
import models.wms  # pylint: disable=unused-import

revision = '0007_facility_members'
down_revision = '0006_catalog'
branch_labels = None
depends_on = None

TABLE = 'wms_facility_members'


def upgrade() -> None:
    '''
        The members table, with its role type and its index of one active
        facility per user.
    '''
    Base.metadata.create_all(bind = op.get_bind(), tables = [Base.metadata.tables[TABLE]])


def downgrade() -> None:
    '''
        Drops the members table.
    '''
    op.drop_table(TABLE)
