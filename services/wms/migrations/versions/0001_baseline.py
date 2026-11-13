# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    The schema as it stood when Alembic came in (13-nov-2026): every table up
    to the movements, created by SQLAlchemy at startup. A database of that
    time is sealed here and migrated forward; nothing to apply.

    Revision: 0001_baseline, the first.
'''

revision = '0001_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    '''
        Nothing to apply: the tables already exist.
    '''


def downgrade() -> None:
    '''
        Nothing to take back.
    '''
