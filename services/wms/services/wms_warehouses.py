'''
    The warehouses of a facility: outlined by their walls inside its ground.

    A warehouse may lean on the border of the ground and share a wall with
    another, never floor. Its code is the client's own, unique among the
    warehouses that stand in the facility, and changes only while it is being
    built; deleting A1 frees A1. Each may be matched to one of VENDER's
    warehouses, whose code receipts and orders name. Every change of a
    facility in use writes a version of its plan (its history).
'''
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Facility, Warehouse, WarehouseVertex
from schemas.wms import (
    LayoutAction,
    WarehouseIn,
    WarehouseOut,
    WarehousesResponse,
    WarehouseStatus,
    VenderMatchIn,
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
    vertices_of
)
from services.wms_layout_records import layout_fits, plan_of
from services.wms_openings import openings_fit
from services.wms_members import check_design
from services.wms_purge import purge_inside
from services.wms_vender import check_vender_warehouse


def warehouse_out(warehouse: Warehouse) -> WarehouseOut:
    '''
        A warehouse as the API answers it, with its code and measures.

        Args:
            warehouse (Warehouse): The row, with its vertices.
    '''
    outline = vertices_of(warehouse.vertices)
    return WarehouseOut(
        warehouse_id = warehouse.id, facility_id = warehouse.facility_id,
        code = warehouse.code, name = warehouse.name, height_m = float(warehouse.height_m),
        status = warehouse.status,
        boundary = as_vertices(outline), measures = measures_of(outline),
        **_vender_fields(warehouse)
    )


def _vender_fields(warehouse: Warehouse) -> dict:
    '''
        What a warehouse shows of the VENDER warehouse it is matched to.

        Args:
            warehouse (Warehouse): The warehouse.

        Returns:
            dict: Its VENDER id, code, description and whether it is for sale;
                all empty when it is not matched.
    '''
    vender = warehouse.vender_warehouse
    return {'vender_warehouse_id': warehouse.vender_warehouse_id,
            'vender_id': vender.vender_id if vender else None,
            'vender_code': vender.code if vender else None,
            'vender_description': vender.description if vender else None,
            'sale': vender.sale if vender else None}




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


def _check_code(
    facility: Facility,
    code: str,
    warehouse_id: int | None = None
) -> None:
    '''
        Refuses a code another warehouse of the facility already has.

        Args:
            facility (Facility): The facility, with its warehouses.
            code (str): The code asked for.
            warehouse_id (int | None): The warehouse being changed, if any.

        Raises:
            RegisterAlreadyExistsError: WAREHOUSE_CODE_EXISTS.
    '''
    if any(one.code == code and one.id != warehouse_id for one in active_warehouses(facility)):
        raise RegisterAlreadyExistsError(detail = WmsError.WAREHOUSE_CODE_EXISTS.value)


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
        The facility's active warehouses, by code.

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
        Adds a warehouse to the facility's plan, being built, with the code
        the client gives it.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.
            data (WarehouseIn): Its code, name, height, walls and why.
            user (str): Who adds it.

        Returns:
            WarehouseOut: The warehouse as stored.

        Raises:
            RegisterAlreadyExistsError: WAREHOUSE_CODE_EXISTS.
    '''
    facility = find_facility(db, client, facility_id)
    check_design(facility.id)
    _check_code(facility, data.code)
    outline = _placed(facility, data)
    warehouse = Warehouse(facility_id = facility.id, code = data.code, name = data.name,
                          height_m = data.height_m, vertices = _walls(outline), created_by = user)
    db.add(warehouse)
    db.flush()
    db.refresh(facility)
    code = warehouse.code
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
        Renames a warehouse, changes its height or reshapes its walls; its
        code changes only while it is being built.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            data (WarehouseIn): Its code, name, height, walls and why.
            user (str): Who changes it.

        Returns:
            WarehouseOut: The warehouse as stored.

        Raises:
            InvalidInputError: CODE_LOCKED for a new code once in use;
                LAYOUT_OUTSIDE_WAREHOUSE or OPENING_OFF_WALL for walls that
                would leave out what stands inside or on them.
            RegisterAlreadyExistsError: WAREHOUSE_CODE_EXISTS.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    check_design(warehouse.facility_id)
    facility = warehouse.facility
    old_code = warehouse.code
    if data.code != old_code:
        if warehouse.status is WarehouseStatus.IN_USE:
            raise InvalidInputError(detail = WmsError.CODE_LOCKED.value)
        _check_code(facility, data.code, warehouse.id)
    outline = _placed(facility, data, warehouse.id)
    reshaped = outline != vertices_of(warehouse.vertices)
    if reshaped and not layout_fits(db, warehouse, outline):
        raise InvalidInputError(detail = LayoutError.LAYOUT_OUTSIDE_WAREHOUSE.value)
    if reshaped and not openings_fit(warehouse, wms_geometry.to_plan(outline,
                                                                     plan_of(db, warehouse))):
        raise InvalidInputError(detail = LayoutError.OPENING_OFF_WALL.value)
    warehouse.code = data.code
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
    code = warehouse.code
    action = LayoutAction.RESHAPE if reshaped else LayoutAction.UPDATE
    wms_history.record_version(db, facility, wms_history.VersionNote(data.note, user),
                               [wms_history.Change(warehouse.id, action, old_code, code)])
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
        Deletes a warehouse being built, with everything inside, in one go;
        its row stays, inactive, for the plan's history and its archived
        kárdex, and its code is free again. A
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
    check_design(warehouse.facility_id)
    purge_inside(db, warehouse)
    warehouse.is_active = False
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    code = warehouse.code
    wms_history.record_version(db, warehouse.facility, wms_history.VersionNote(None, user),
                               [wms_history.Change(warehouse.id, LayoutAction.DELETE, code, None)])
    message = (f'{user} removed warehouse {code} ({warehouse.id}) '
               f'of facility {warehouse.facility_id}.')
    logger.info(message)
    return warehouse_out(warehouse)


def match_vender_warehouse(
    db: Session,
    client: str,
    target: tuple[int, VenderMatchIn],
    user: str
) -> WarehouseOut:
    '''
        Matches a warehouse of the layout to one of the warehouses VENDER
        sent, so its receipts and orders reach it; it is what lets the
        warehouse be put in use. VENDER's data is a reference: the warehouse
        keeps its own code and layout.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            target (tuple[int, VenderMatchIn]): The warehouse and VENDER's
                warehouse, or none to undo the match.
            user (str): Who matches it.

        Returns:
            WarehouseOut: The warehouse, with VENDER's data.

        Raises:
            RegisterNotFoundError: VENDER_WAREHOUSE_NOT_FOUND.
            RegisterAlreadyExistsError: VENDER_WAREHOUSE_TAKEN.
    '''
    warehouse_id, data = target
    warehouse = find_warehouse(db, client, warehouse_id)
    check_design(warehouse.facility_id)
    check_vender_warehouse(db, client, data.vender_warehouse_id, warehouse.id)
    warehouse.vender_warehouse_id = data.vender_warehouse_id
    warehouse.updated_by = user
    warehouse.updated_at = get_current_time_gmt()
    db.flush()
    db.refresh(warehouse)
    message = (f'{user} matched warehouse {warehouse.code} ({warehouse.id}) to VENDER '
               f'warehouse {data.vender_warehouse_id}.')
    logger.info(message)
    return warehouse_out(warehouse)
