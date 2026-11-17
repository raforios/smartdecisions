# Alembic names the revision files and their module variables itself, and fills
# alembic.op when it runs them. pylint: disable=invalid-name,no-member
'''
    Without the pivot area (Rafael, 17-nov-2026: «quita lo del pivote»; the
    facility's vehicles take its place and two locations exchange straight).
    Each pivot area already drawn becomes a floor area of its client, keeping
    its place, its level and what it holds; its number moves to the next free
    one when a floor area of the same aisle already has it, so no two codes
    match. Its kind goes, and so does the column that marked it.

    Revision: 0009_no_pivot, after 0008_vehicles.
'''
from alembic import op
import sqlalchemy as sa

revision = '0009_no_pivot'
down_revision = '0008_vehicles'
branch_labels = None
depends_on = None

TYPES = sa.table('wms_element_types', sa.column('id', sa.Integer), sa.column('client', sa.String),
                 sa.column('code', sa.String), sa.column('is_pivot', sa.Boolean))
ELEMENTS = sa.table('wms_elements', sa.column('id', sa.Integer),
                    sa.column('warehouse_id', sa.Integer), sa.column('element_type_id', sa.Integer),
                    sa.column('aisle_id', sa.Integer), sa.column('number', sa.Integer))
VERSION_ELEMENTS = sa.table('wms_version_elements', sa.column('element_type_id', sa.Integer))


def _free_number(
    bind: sa.Connection,
    floor_id: int,
    element: sa.Row
) -> int:
    '''
        The element's number, or the next one after the floor areas of its
        warehouse and aisle when one of them already has it.
    '''
    same_place = sa.and_(ELEMENTS.c.warehouse_id == element.warehouse_id,
                         ELEMENTS.c.element_type_id == floor_id,
                         ELEMENTS.c.aisle_id.is_(None) if element.aisle_id is None
                         else ELEMENTS.c.aisle_id == element.aisle_id)
    taken = bind.execute(sa.select(ELEMENTS.c.number).where(same_place)).scalars().all()
    return element.number if element.number not in taken else max(taken) + 1


def upgrade() -> None:
    '''
        Pivot areas to floor areas, then away with the pivot kind and its flag.
    '''
    bind = op.get_bind()
    # A database adopted from before Alembic is made from today's models: no flag.
    if 'is_pivot' not in {column['name'] for column in
                          sa.inspect(bind).get_columns('wms_element_types')}:
        return
    pivots = bind.execute(sa.select(TYPES.c.id, TYPES.c.client).where(TYPES.c.is_pivot)).all()
    for pivot in pivots:
        floor_id = bind.execute(sa.select(TYPES.c.id).where(
            TYPES.c.client == pivot.client, TYPES.c.code == 'FLOOR')).scalar()
        # A client without the floor kind keeps this one as an ordinary kind.
        if floor_id is None:
            continue
        elements = bind.execute(sa.select(ELEMENTS).where(
            ELEMENTS.c.element_type_id == pivot.id)).all()
        for element in elements:
            bind.execute(ELEMENTS.update().where(ELEMENTS.c.id == element.id).values(
                element_type_id = floor_id, number = _free_number(bind, floor_id, element)))
        bind.execute(VERSION_ELEMENTS.update().where(
            VERSION_ELEMENTS.c.element_type_id == pivot.id).values(element_type_id = floor_id))
        bind.execute(TYPES.delete().where(TYPES.c.id == pivot.id))
    with op.batch_alter_table('wms_element_types') as batch:
        batch.drop_column('is_pivot')


def downgrade() -> None:
    '''
        The flag comes back, false everywhere; the pivot areas stay floor areas.
    '''
    op.add_column('wms_element_types', sa.Column('is_pivot', sa.Boolean(), nullable = False,
                                                 server_default = sa.false()))
