'''
    The client's facilities: their data, where they are and their ground.

    The client is the company the token names, part of every query: another
    client's facility answers exactly like a missing one. A facility is saved
    only with a closed outline that is a surface of its own, and its ground
    can only change while its warehouses still fit inside it. The answers
    carry the measures of the outline, computed every time and never stored.
'''
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from core.utils import get_current_time_gmt
from models.wms import Facility, FacilityVertex, Warehouse
from schemas.wms import (
    FacilitiesResponse,
    FacilityIn,
    FacilityOut,
    OutlineMeasures,
    Vertex,
    WarehouseStatus,
    WmsError
)
from services import wms_geometry, wms_purge
from services.wms_members import check_design, sees


def vertices_of(rows: list) -> list[tuple[float, float]]:
    '''
        The stored vertices of an outline as (lat, lng), in order.

        Args:
            rows (list): Vertex rows with `lat` and `lng`, already ordered.

        Returns:
            list[tuple[float, float]]: The outline.
    '''
    return [(float(row.lat), float(row.lng)) for row in rows]


def measures_of(outline: list[tuple[float, float]]) -> OutlineMeasures:
    '''
        What is measured from an outline, rounded to the centimetre.

        Args:
            outline (list[tuple[float, float]]): The vertices as (lat, lng).

        Returns:
            OutlineMeasures: Surface, perimeter, sides and the box that holds it.
    '''
    measures = wms_geometry.measure(outline)
    return OutlineMeasures(area_m2 = round(measures.area_m2, 2),
                           perimeter_m = round(measures.perimeter_m, 2),
                           sides_m = [round(side, 2) for side in measures.sides_m],
                           width_m = round(measures.width_m, 2),
                           length_m = round(measures.length_m, 2))


def as_vertices(outline: list[tuple[float, float]]) -> list[Vertex]:
    '''
        An outline as the API answers it.

        Args:
            outline (list[tuple[float, float]]): The vertices as (lat, lng).
    '''
    return [Vertex(lat = lat, lng = lng) for lat, lng in outline]


def facility_out(facility: Facility) -> FacilityOut:
    '''
        A facility as the API answers it, with its measures.

        Args:
            facility (Facility): The row, with its vertices.
    '''
    outline = vertices_of(facility.vertices)
    return FacilityOut(
        facility_id = facility.id, code = facility.code, name = facility.name,
        city = facility.city, address = facility.address, phone = facility.phone,
        email = facility.email, lat = float(facility.lat), lng = float(facility.lng),
        boundary = as_vertices(outline), measures = measures_of(outline),
        created_at = facility.created_at
    )


def find_facility(
    db: Session,
    client: str,
    facility_id: int
) -> Facility:
    '''
        One of the client's facilities.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.

        Returns:
            Facility: The row.

        Raises:
            RegisterNotFoundError: FACILITY_NOT_FOUND, also for another client's.
    '''
    facility = db.scalar(select(Facility).where(Facility.id == facility_id,
                                                Facility.client == client))
    # One the caller does not work in answers as if it did not exist.
    if facility is None or not sees(facility.id):
        raise RegisterNotFoundError(detail = WmsError.FACILITY_NOT_FOUND.value)
    return facility


# What a coordinate column keeps (Numeric(10, 7), about a centimetre).
COORDINATE_DECIMALS = 7


def received_outline(boundary: list[Vertex]) -> list[tuple[float, float]]:
    '''
        The vertices received, to the precision they are stored with: an
        outline sent back unchanged compares equal to the stored one.

        Args:
            boundary (list[Vertex]): The vertices received.
    '''
    return [(round(vertex.lat, COORDINATE_DECIMALS), round(vertex.lng, COORDINATE_DECIMALS))
            for vertex in boundary]


def _outline(boundary: list[Vertex]) -> list[tuple[float, float]]:
    '''
        The vertices received, checked to close a surface of their own.

        Args:
            boundary (list[Vertex]): The vertices received.

        Raises:
            InvalidInputError: TOO_FEW_VERTICES, OUTLINE_CROSSES_ITSELF or
                OUTLINE_WITHOUT_SURFACE.
    '''
    outline = received_outline(boundary)
    problem = wms_geometry.outline_problem(outline)
    if problem:
        raise InvalidInputError(detail = problem.value)
    return outline


def _check_code(
    db: Session,
    client: str,
    code: str,
    facility_id: int | None = None
) -> None:
    '''
        Refuses a code the client already uses for another facility.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            code (str): The code asked for.
            facility_id (int | None): The facility being corrected, if any.

        Raises:
            RegisterAlreadyExistsError: FACILITY_CODE_EXISTS.
    '''
    taken = db.scalar(select(Facility.id).where(Facility.client == client, Facility.code == code,
                                                Facility.id != (facility_id or 0)))
    if taken is not None:
        raise RegisterAlreadyExistsError(detail = WmsError.FACILITY_CODE_EXISTS.value)


def _apply(
    facility: Facility,
    data: FacilityIn,
    outline: list[tuple[float, float]]
) -> None:
    '''
        Writes the data and the ground received onto the row.

        Args:
            facility (Facility): The row.
            data (FacilityIn): Its data.
            outline (list[tuple[float, float]]): Its ground, already checked.
    '''
    for field in ('code', 'name', 'city', 'address', 'phone', 'email', 'lat', 'lng'):
        setattr(facility, field, getattr(data, field))
    facility.vertices = [FacilityVertex(position = index + 1, lat = lat, lng = lng)
                         for index, (lat, lng) in enumerate(outline)]


def list_facilities(
    db: Session,
    client: str
) -> FacilitiesResponse:
    '''
        The client's facilities the caller sees, by code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            FacilitiesResponse: Each with its ground and measures.
    '''
    rows = db.scalars(select(Facility).where(Facility.client == client)
                      .order_by(Facility.code)).all()
    return FacilitiesResponse(items = [facility_out(row) for row in rows if sees(row.id)])


def get_facility(
    db: Session,
    client: str,
    facility_id: int
) -> FacilityOut:
    '''
        One facility with its ground and measures.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.

        Returns:
            FacilityOut: The facility.
    '''
    return facility_out(find_facility(db, client, facility_id))


def create_facility(
    db: Session,
    client: str,
    data: FacilityIn,
    user: str
) -> FacilityOut:
    '''
        Registers a facility with its closed ground.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (FacilityIn): Its data, coordinates and ground.
            user (str): Who registers it.

        Returns:
            FacilityOut: The facility as stored.
    '''
    outline = _outline(data.boundary)
    _check_code(db, client, data.code)
    facility = Facility(client = client, created_by = user)
    _apply(facility, data, outline)
    db.add(facility)
    db.flush()
    message = f'{user} registered facility {facility.code} ({facility.id}) for {client}.'
    logger.info(message)
    return facility_out(facility)


def update_facility(
    db: Session,
    client: str,
    facility_id: int,
    data: FacilityIn,
    user: str
) -> FacilityOut:
    '''
        Corrects a facility's data or reshapes its ground; the new ground
        must still hold every active warehouse.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.
            data (FacilityIn): Its data, coordinates and ground.
            user (str): Who corrects it.

        Returns:
            FacilityOut: The facility as stored.

        Raises:
            InvalidInputError: WAREHOUSE_OUTSIDE_SITE when a warehouse would
                be left out of the new ground.
    '''
    facility = find_facility(db, client, facility_id)
    check_design(facility.id)
    outline = _outline(data.boundary)
    _check_code(db, client, data.code, facility_id)
    centre = wms_geometry.centre_of(outline)
    site = wms_geometry.to_plane(outline, centre)
    for warehouse in facility.warehouses:
        walls = wms_geometry.to_plane(vertices_of(warehouse.vertices), centre)
        if warehouse.is_active and not wms_geometry.lies_within(walls, site):
            raise InvalidInputError(detail = WmsError.WAREHOUSE_OUTSIDE_SITE.value)
    # The old vertices go first: their positions are unique and the new ones reuse them.
    facility.vertices.clear()
    db.flush()
    _apply(facility, data, outline)
    facility.updated_by = user
    facility.updated_at = get_current_time_gmt()
    db.flush()
    message = f'{user} corrected facility {facility.code} ({facility.id}) of {client}.'
    logger.info(message)
    return facility_out(facility)


def code_order(code: str) -> list:
    '''
        A code in the order people read it: A1P1R2 before A1P1R10.

        Args:
            code (str): The code.
    '''
    return [int(part) if part.isdigit() else part for part in re.split(r'(\d+)', code)]


def active_warehouses(facility: Facility) -> list[Warehouse]:
    '''
        The facility's warehouses that stand, by code: A2 before A10.

        Args:
            facility (Facility): The facility.
    '''
    standing = [one for one in facility.warehouses if one.is_active]
    return sorted(standing, key = lambda one: code_order(one.code))


def facility_in_use(facility: Facility) -> bool:
    '''
        Whether the facility is in use: one of its warehouses is (Rafael,
        14-nov-2026). It has no status of its own.

        Args:
            facility (Facility): The facility.
    '''
    return any(one.status is WarehouseStatus.IN_USE for one in active_warehouses(facility))


def find_warehouse(
    db: Session,
    client: str,
    warehouse_id: int
) -> Warehouse:
    '''
        One of the client's active warehouses.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            Warehouse: The row.

        Raises:
            RegisterNotFoundError: WAREHOUSE_NOT_FOUND, also for another client's.
    '''
    warehouse = db.scalar(select(Warehouse).join(Facility).where(
        Warehouse.id == warehouse_id, Warehouse.is_active.is_(True), Facility.client == client))
    if warehouse is None or not sees(warehouse.facility_id):
        raise RegisterNotFoundError(detail = WmsError.WAREHOUSE_NOT_FOUND.value)
    return warehouse


def delete_facility(
    db: Session,
    client: str,
    facility_id: int,
    user: str
) -> FacilityOut:
    '''
        Deletes a facility with its warehouses, when none of them is in use
        (Rafael, 14-nov-2026).

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            facility_id (int): The facility.
            user (str): Who deletes it.

        Returns:
            FacilityOut: The facility as it was.
    '''
    facility = find_facility(db, client, facility_id)
    answer = facility_out(facility)
    wms_purge.delete_facility(db, facility, user)
    return answer
