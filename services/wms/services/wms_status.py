'''
    A warehouse's status. Being built, it is drawn and
    tried freely and nothing is history. Put in use, its layout as it stands
    is the first version of its history. It goes back to being built only
    empty, nothing in it and nothing set aside for an order; its movements
    are archived with their codes, so its kárdex survives whatever is
    redrawn or deleted afterwards.
'''
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Warehouse
from models.wms_stock import ArchivedMovement, Movement
from schemas.wms import WarehouseOut, WarehouseStatus, WarehouseStatusIn, WmsError
from services import wms_history, wms_layout_history
from services.wms import find_warehouse
from services.wms_members import check_design
from services.wms_outbound import open_reservations
from services.wms_purge import purge_levels
from services.wms_stock import holdings, spots_of
from services.wms_warehouses import warehouse_out

# Quantities come with three decimals: below this, nothing is left.
_EPSILON = 1e-6


def _archive(
    db: Session,
    warehouse: Warehouse,
    user: str
) -> int:
    '''
        Copies every movement of the warehouse's locations to the archive,
        with the codes of its locations, and drops them from the live
        kárdex, together with the reservations of those locations.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse, empty.
            user (str): Who archives.

        Returns:
            int: How many movements were archived.
    '''
    codes = {spot.level.id: spot.code
             for spot in spots_of(db, warehouse.facility.client, [warehouse])}
    rows = db.scalars(select(Movement).where(or_(Movement.from_level_id.in_(codes),
                                                 Movement.to_level_id.in_(codes)))).all()
    db.add_all([ArchivedMovement(
        warehouse_id = warehouse.id, kind = row.kind, product_id = row.product_id,
        lot_id = row.lot_id, from_code = codes.get(row.from_level_id),
        to_code = codes.get(row.to_level_id), quantity = row.quantity,
        created_by = row.created_by, moved_at = row.created_at, archived_by = user
    ) for row in rows])
    db.flush()
    purge_levels(db, list(codes))
    return len(rows)


def _is_empty(
    db: Session,
    warehouse: Warehouse
) -> bool:
    '''
        Whether the warehouse holds nothing and has nothing set aside.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
    '''
    level_ids = [spot.level.id for spot in spots_of(db, warehouse.facility.client, [warehouse])]
    if not level_ids:
        return True
    reserved = open_reservations(db, level_ids).values()
    return not holdings(db, level_ids) and all(quantity <= _EPSILON for quantity in reserved)


def set_status(
    db: Session,
    client: str,
    warehouse_id: int,
    data: WarehouseStatusIn,
    user: str
) -> WarehouseOut:
    '''
        Puts a warehouse in use, once it is matched to one of VENDER's, or
        back to being built when it is empty.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            data (WarehouseStatusIn): The status.
            user (str): Who changes it.

        Returns:
            WarehouseOut: The warehouse.

        Raises:
            InvalidInputError: WAREHOUSE_NOT_EMPTY to go back to being built;
                VENDER_WAREHOUSE_REQUIRED to put in use a warehouse not matched
                to one of VENDER's, which could receive nothing.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    check_design(warehouse.facility_id)
    if data.status is warehouse.status:
        return warehouse_out(warehouse)
    if data.status is WarehouseStatus.IN_USE and warehouse.vender_warehouse_id is None:
        raise InvalidInputError(detail = WmsError.VENDER_WAREHOUSE_REQUIRED.value)
    note = wms_history.VersionNote(None, user)
    archived = 0
    if data.status is WarehouseStatus.BUILDING:
        if not _is_empty(db, warehouse):
            raise InvalidInputError(detail = WmsError.WAREHOUSE_NOT_EMPTY.value)
        # The facility's last version while it is still in use.
        wms_history.record_version(db, warehouse.facility, note, [])
        archived = _archive(db, warehouse, user)
    warehouse.status = data.status
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    if data.status is WarehouseStatus.IN_USE:
        # Where its history starts: the layout and the plan as they stand.
        wms_layout_history.record_version(db, warehouse, wms_layout_history.Author(None, user), [])
        wms_history.record_version(db, warehouse.facility, note, [])
    message = (f'{user} put warehouse {warehouse.code} ({warehouse.id}) as '
               f'{data.status.value}; {archived} movement(s) archived.')
    logger.info(message)
    return warehouse_out(warehouse)
