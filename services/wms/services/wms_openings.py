'''
    The doors and windows on a warehouse's walls, and the aisles' priority.

    Each one sits on a wall (from vertex n to the next) and must fit in it
    without stepping on another of the same wall. The loading doors are what
    the warehouse works from: the nearer an aisle is to one, the more it is
    used, so its priority is 1 for the nearest. The priority is worked out
    every time, never stored: it follows the aisles and doors as they move.
'''
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from models.wms import Warehouse
from models.wms_layout import Aisle, Opening, OpeningColumns
from schemas.wms_layout import LayoutError, OpeningIn, OpeningKind, OpeningOut
from services.wms_geometry import Point
from services.wms_layout_records import plan_of, walls_on_plan

# Measures come in centimetres: below this, two ends touch without stepping on each other.
_EPSILON = 1e-6


def wall_of(
    walls: list[Point],
    wall: int
) -> tuple[Point, Point] | None:
    '''
        A wall on the plan: from vertex n to the next, the last to the first.

        Args:
            walls (list[Point]): The walls' vertices on the plan.
            wall (int): The wall, from 1.

        Returns:
            tuple[Point, Point] | None: Its ends, or None when there is no such wall.
    '''
    if not 1 <= wall <= len(walls):
        return None
    return walls[wall - 1], walls[wall % len(walls)]


def _fits(
    opening: OpeningIn | OpeningColumns,
    walls: list[Point]
) -> bool:
    '''
        Whether a door or window lies within its wall.

        Args:
            opening (OpeningIn | OpeningColumns): What was received or a row.
            walls (list[Point]): The walls' vertices on the plan.
    '''
    ends = wall_of(walls, opening.wall)
    if ends is None:
        return False
    return float(opening.offset_m) + float(opening.width_m) <= math.dist(*ends) + _EPSILON


def check_openings(
    openings: list[OpeningIn],
    walls: list[Point]
) -> None:
    '''
        Refuses doors and windows out of their wall or stepping on another.

        Args:
            openings (list[OpeningIn]): What was received.
            walls (list[Point]): The walls' vertices on the plan.

        Raises:
            InvalidInputError: OPENING_OFF_WALL or OPENINGS_OVERLAP.
    '''
    if not all(_fits(opening, walls) for opening in openings):
        raise InvalidInputError(detail = LayoutError.OPENING_OFF_WALL.value)
    by_wall: dict[int, list[OpeningIn]] = {}
    for opening in openings:
        by_wall.setdefault(opening.wall, []).append(opening)
    for same_wall in by_wall.values():
        spans = sorted((one.offset_m, one.offset_m + one.width_m) for one in same_wall)
        if any(spans[i + 1][0] < spans[i][1] - _EPSILON for i in range(len(spans) - 1)):
            raise InvalidInputError(detail = LayoutError.OPENINGS_OVERLAP.value)


def openings_of(warehouse: Warehouse) -> list[Opening]:
    '''
        The warehouse's doors and windows, wall by wall.

        Args:
            warehouse (Warehouse): The warehouse.
    '''
    session = Session.object_session(warehouse)
    return list(session.scalars(select(Opening).where(Opening.warehouse_id == warehouse.id)
                                .order_by(Opening.wall, Opening.offset_m, Opening.id)).all())


def openings_fit(
    warehouse: Warehouse,
    walls: list[Point]
) -> bool:
    '''
        Whether every door and window would still fit in its wall.

        Args:
            warehouse (Warehouse): The warehouse.
            walls (list[Point]): The walls' vertices on the plan.
    '''
    return all(_fits(row, walls) for row in openings_of(warehouse))


def opening_out(row: OpeningColumns) -> OpeningOut:
    '''
        A door or window as the API answers it.

        Args:
            row (OpeningColumns): The row (or its copy in a version).
    '''
    return OpeningOut(
        opening_id = getattr(row, 'opening_id', None) or row.id, kind = row.kind,
        name = row.name, wall = row.wall, offset_m = float(row.offset_m),
        width_m = float(row.width_m), height_m = float(row.height_m),
        sill_m = None if row.sill_m is None else float(row.sill_m))


def save_openings(
    db: Session,
    warehouse: Warehouse,
    openings: list[OpeningIn]
) -> None:
    '''
        Writes the doors and windows received and removes those left out.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            openings (list[OpeningIn]): What was received.
    '''
    existing = {row.id: row for row in openings_of(warehouse)}
    kept = set()
    for item in openings:
        row = existing.get(item.opening_id) or Opening(warehouse_id = warehouse.id)
        for field in ('kind', 'name', 'wall', 'offset_m', 'width_m', 'height_m', 'sill_m'):
            setattr(row, field, getattr(item, field))
        db.add(row)
        db.flush()
        kept.add(row.id)
    for opening_id, row in existing.items():
        if opening_id not in kept:
            db.delete(row)
    db.flush()


def door_points(
    openings: list[OpeningColumns],
    walls: list[Point]
) -> list[Point]:
    '''
        The middle of each loading door on the plan.

        Args:
            openings (list[OpeningColumns]): The doors and windows.
            walls (list[Point]): The walls' vertices on the plan.
    '''
    points = []
    for row in openings:
        ends = wall_of(walls, row.wall)
        if row.kind is not OpeningKind.LOADING_DOOR or ends is None:
            continue
        length = math.dist(*ends)
        if length <= _EPSILON:
            continue
        share = (float(row.offset_m) + float(row.width_m) / 2) / length
        (start_x, start_y), (end_x, end_y) = ends
        points.append((start_x + (end_x - start_x) * share, start_y + (end_y - start_y) * share))
    return points


def loading_doors(
    db: Session,
    warehouse: Warehouse
) -> list[Point]:
    '''
        The middle of each loading door of a warehouse, on its plan.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
    '''
    return door_points(openings_of(warehouse), walls_on_plan(warehouse, plan_of(db, warehouse)))


def to_door(
    where: Point,
    doors: list[Point]
) -> float:
    '''
        How far a point is from the nearest loading door; 0 without any.

        Args:
            where (Point): The point on the plan.
            doors (list[Point]): The loading doors.
    '''
    return min((math.dist(where, door) for door in doors), default = 0.0)


def aisle_priorities(
    aisles: list[Aisle],
    doors: list[Point]
) -> dict[int, int]:
    '''
        Each aisle's priority: 1 for the one whose middle is nearest to a
        loading door, then on; at the same distance, by number. None
        without loading doors.

        Args:
            aisles (list[Aisle]): The aisles.
            doors (list[Point]): The loading doors.

        Returns:
            dict[int, int]: The priority by aisle id.
    '''
    if not doors:
        return {}
    middles = {row.id: (float(row.pos_x_m) + float(row.width_m) / 2,
                        float(row.pos_y_m) + float(row.length_m) / 2) for row in aisles}
    ranked = sorted(aisles, key = lambda row: (round(to_door(middles[row.id], doors), 3),
                                               row.number))
    return {row.id: rank for rank, row in enumerate(ranked, 1)}
