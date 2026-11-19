# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Why a message was refused whole, as the PostgreSQL ENUM of the reasons
    (`wms_inbound_error`, already there for the items set aside) instead of
    text: only a receipt or an order is refused whole, always for one of
    those reasons.

    Revision: 0013_refusal_reason, after 0012_integration_log.
'''
from alembic import op
import sqlalchemy as sa

from models.wms_columns import enum_of
from schemas.wms_inbound import InboundError

revision = '0013_refusal_reason'
down_revision = '0012_integration_log'
branch_labels = None
depends_on = None


def upgrade() -> None:
    '''
        The column again, as the ENUM: the records are test data, the reasons
        they held as text are not carried over.
    '''
    op.drop_column('wms_integration_messages', 'refused')
    op.add_column('wms_integration_messages',
                  sa.Column('refused', enum_of(InboundError), nullable = True))


def downgrade() -> None:
    '''
        The column back as text.
    '''
    op.drop_column('wms_integration_messages', 'refused')
    op.add_column('wms_integration_messages',
                  sa.Column('refused', sa.String(60), nullable = True))
