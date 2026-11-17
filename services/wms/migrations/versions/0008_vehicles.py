# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The vehicles of each facility (Rafael, 17-nov-2026): a forklift or
    similar with how much it carries by weight, in place of the pivot area;
    a move made with one says how many trips it takes.

    Revision: 0008_vehicles, after 0007_facility_members.
'''
from alembic import op

import models.wms  # pylint: disable=unused-import
from models.wms_stock import Vehicle

revision = '0008_vehicles'
down_revision = '0007_facility_members'
branch_labels = None
depends_on = None


def upgrade() -> None:
    '''
        The vehicles table.
    '''
    Vehicle.__table__.create(bind = op.get_bind(), checkfirst = True)


def downgrade() -> None:
    '''
        Drops the vehicles table.
    '''
    Vehicle.__table__.drop(bind = op.get_bind())
