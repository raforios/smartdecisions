'''
    The warehouses of a facility: outlined by their walls inside its ground.

    A warehouse may lean on the border of the ground and share a wall with
    another, never floor. Its code is `A` and its number, which never repeats
    within the facility: a removed warehouse stays as an inactive row. Every
    change writes a version of the facility's plan (its history).
'''
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Facility, Warehouse, WarehouseVertex
from schemas.wms import (
    LayoutAction,
    WarehouseIn,
    WarehouseOut,
    WarehousesResponse,
    WarehouseStatus,
    WarehouseStatusIn,
    WmsError
)
from schemas.wms_layout import LayoutError
from services import wms_geometry, wms_history
from services.wms import (
    active_warehouses,
    find_warehouse,
    as_vertices,
    find_facility,
    measures_of,
    received_outline,
    vertices_of,
    warehouse_code
)
from services.wms_layout_records import layout_fits
from services.wms_purge import purge_inside


def warehouse_out(warehouse: Warehouse) -> WarehouseOut:
    '''
        A warehouse as the API answers it, with its code and measures.

        Args:
            warehouse (Warehouse): The row, with its vertices.
    '''
    outline = vertices_of(warehouse.vertices)
    return WarehouseOut(
        warehouse_id = warehouse.id, facility_id = warehouse.facility_id,
        number = warehouse.number, code = warehouse_code(warehouse.number),
        name = warehouse.name, height_m = float(warehouse.height_m), status = warehouse.status,
        boundary = as_vertices(outline), measures = measures_of(outline)
    )




def _placed(
    facility: Facility,
    data: WarehouseIn,
    warehouse_id: int | None = None
) -> list[tuple[float, float]]:
    '''
        The walls received, checked against the ground and the other
        warehouses.

        Args:
            facility (Facility): The facility, with its ground and warehouses.
            data (WarehouseIn): The warehouse received.
            warehouse_id (int | None): The warehouse being changed, left out of the others.

        Raises:
            InvalidInputError: The outline's problem, WAREHOUSE_OUTSIDE_SITE
                or WAREHOUSES_OVERLAP.
    '''
    outline = received_outline(data.boundary)
    others = [vertices_of(one.vertices) for one in active_warehouses(facility)
              if one.id != warehouse_id]
    problem = wms_geometry.placement_problem(outline, vertices_of(facility.vertices), others)
    if problem:
        raise InvalidInputError(detail = problem.value)
    return outline


def _walls(outline: list[tuple[float, float]]) -> list[WarehouseVertex]:
    '''
        The walls of a warehouse as its vertex rows, numbered from 1.

        Args:
            outline (list[tuple[float, float]]): The walls as (lat, lng), in order.
    '''
    return [WarehouseVertex(position = index + 1, lat = lat, lng = lng)
            for index, (lat, lng) in enumerate(outline)]


def list_warehouses(
    db: Session,
    client: str,
    facility_id: int
) -> WarehousesResponse:
    '''
        The facility's active warehouses, by number.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.

        Returns:
            WarehousesResponse: Each with its walls and measures.
    '''
    facility = find_facility(db, client, facility_id)
    return WarehousesResponse(items = [warehouse_out(one) for one in active_warehouses(facility)])


def create_warehouse(
    db: Session,
    client: str,
    facility_id: int,
    data: WarehouseIn,
    user: str
) -> WarehouseOut:
    '''
        Adds a warehouse to the facility's plan, with the next number.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.
            data (WarehouseIn): Its name, height, walls and why.
            user (str): Who adds it.

        Returns:
            WarehouseOut: The warehouse as stored.
    '''
    facility = find_facility(db, client, facility_id)
    outline = _placed(facility, data)
    last = db.scalar(select(func.max(Warehouse.number)).where(Warehouse.facility_id == facility.id))
    warehouse = Warehouse(facility_id = facility.id, number = (last or 0) + 1, name = data.name,
                          height_m = data.height_m, vertices = _walls(outline), created_by = user)
    db.add(warehouse)
    db.flush()
    db.refresh(facility)
    code = warehouse_code(warehouse.number)
    wms_history.record_version(db, facility, wms_history.VersionNote(data.note, user),
                               [wms_history.Change(warehouse.id, LayoutAction.CREATE, None, code)])
    message = f'{user} added warehouse {code} ({warehouse.id}) to facility {facility.id}.'
    logger.info(message)
    return warehouse_out(warehouse)


def update_warehouse(
    db: Session,
    client: str,
    warehouse_id: int,
    data: WarehouseIn,
    user: str
) -> WarehouseOut:
    '''
        Renames a warehouse, changes its height or reshapes its walls.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            data (WarehouseIn): Its name, height, walls and why.
            user (str): Who changes it.

        Returns:
            WarehouseOut: The warehouse as stored.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    facility = warehouse.facility
    outline = _placed(facility, data, warehouse.id)
    reshaped = outline != vertices_of(warehouse.vertices)
    if reshaped and not layout_fits(db, warehouse, outline):
        raise InvalidInputError(detail = LayoutError.LAYOUT_OUTSIDE_WAREHOUSE.value)
    warehouse.name = data.name
    warehouse.height_m = data.height_m
    if reshaped:
        # The old vertices go first: their positions are unique and the new ones reuse them.
        warehouse.vertices.clear()
        db.flush()
        warehouse.vertices = _walls(outline)
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    code = warehouse_code(warehouse.number)
    action = LayoutAction.RESHAPE if reshaped else LayoutAction.UPDATE
    wms_history.record_version(db, facility, wms_history.VersionNote(data.note, user),
                               [wms_history.Change(warehouse.id, action, code, code)])
    message = f'{user} changed warehouse {code} ({warehouse.id}) of facility {facility.id}.'
    logger.info(message)
    return warehouse_out(warehouse)


def remove_warehouse(
    db: Session,
    client: str,
    warehouse_id: int,
    user: str
) -> WarehouseOut:
    '''
        Deletes a warehouse being built, with everything inside, in one go
        (Rafael, 14-nov-2026); its row stays, inactive, so its number is never
        given to another one and the plan's history still names it. A
        warehouse in use is not deleted.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            user (str): Who removes it.

        Returns:
            WarehouseOut: The warehouse as it was.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    purge_inside(db, warehouse)
    warehouse.is_active = False
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    code = warehouse_code(warehouse.number)
    wms_history.record_version(db, warehouse.facility, wms_history.VersionNote(None, user),
                               [wms_history.Change(warehouse.id, LayoutAction.DELETE, code, None)])
    message = (f'{user} removed warehouse {code} ({warehouse.id}) '
               f'of facility {warehouse.facility_id}.')
    logger.info(message)
    return warehouse_out(warehouse)


def set_status(
    db: Session,
    client: str,
    warehouse_id: int,
    data: WarehouseStatusIn,
    user: str
) -> WarehouseOut:
    '''
        Puts a warehouse being built in use; from then on it is not deleted.
        It does not go back.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            data (WarehouseStatusIn): The status.
            user (str): Who changes it.

        Returns:
            WarehouseOut: The warehouse.

        Raises:
            InvalidInputError: STATUS_NOT_ALLOWED to go back to being built.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    if data.status is WarehouseStatus.BUILDING and warehouse.status is WarehouseStatus.IN_USE:
        raise InvalidInputError(detail = WmsError.STATUS_NOT_ALLOWED.value)
    warehouse.status = data.status
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    message = f'{user} put warehouse {warehouse.id} as {data.status.value}.'
    logger.info(message)
    return warehouse_out(warehouse)
