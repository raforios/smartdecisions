'''
    WMS Models: the movements of products between locations — the kárdex.

    Stock is not kept as a number anywhere: what a location holds is what
    moved into it minus what moved out. Every movement is immutable and says
    who did it and what it came from.
'''
from sqlalchemy import CheckConstraint, Column, Integer, Numeric, String
from sqlalchemy.orm import relationship

from core.db_connection import Base
from models.wms_columns import created_stamp, enum_of, parent, user
from schemas.wms_stock import MovementKind


class Movement(Base):  # pylint: disable=too-few-public-methods
    '''
        A quantity of a product and lot, in its base unit, from a location,
        to a location, or both. A placement only has a destination; a pick
        only an origin.
    '''
    __tablename__ = 'wms_movements'
    __table_args__ = (
        CheckConstraint('quantity > 0', name = 'ck_wms_movement_quantity'),
        CheckConstraint('from_level_id IS NOT NULL OR to_level_id IS NOT NULL',
                        name = 'ck_wms_movement_somewhere'),
    )

    id = Column(Integer, primary_key = True, index = True)
    client = Column(String(120), nullable = False, index = True)
    kind = Column(enum_of(MovementKind), nullable = False)
    product_id = parent('wms_products')
    lot_id = parent('wms_lots', nullable = True)
    from_level_id = parent('wms_element_levels', nullable = True)
    to_level_id = parent('wms_element_levels', nullable = True)
    quantity = Column(Numeric(14, 3), nullable = False)
    inbound_line_id = parent('wms_inbound_lines', nullable = True)
    reservation_id = parent('wms_outbound_reservations', nullable = True)
    created_by = user()
    created_at = created_stamp()

    product = relationship('Product')
    lot = relationship('Lot')
