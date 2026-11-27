'''
    A proposed layout for an empty warehouse being built: a base the person
    in charge adjusts in the editor and saves, to build the warehouse
    sooner. Nothing is saved here, and a warehouse that already has a
    layout, or is in use, is never proposed one.

    Parallel aisles cross the warehouse with rows of one kind of element on
    both sides: back to back between two aisles, and a single row against
    the walls at the ends, so every element faces an aisle. As many aisles
    as fit, all the same way; both ways are tried and the one that holds
    more elements wins (the longest wall first when they tie). The room
    kept along the walls and in front of each loading door stays free; an
    element that would step on it, or stand out of irregular walls, is left
    out, and each aisle runs only as far as its elements. What is left
    beside the last aisle can become floor zones on an aisle of their own.
    The aisles are numbered from the nearest to a loading door.
'''
import math
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from models.wms import Warehouse
from models.wms_layout import Aisle, Element, ElementType
from schemas.wms import WarehouseStatus, WmsError
from schemas.wms_layout import AisleIn, ElementIn, LayoutDraftIn, LayoutError, LayoutIn, LevelIn
from schemas.wms_layout import OpeningIn, OpeningKind
from services import wms_geometry
from services.wms import find_warehouse
from services.wms_geometry import Point
from services.wms_layout_records import client_types, find_type, plan_of, walls_on_plan
from services.wms_layout_records import warehouse_rows
from services.wms_members import check_design
from services.wms_openings import door_points, opening_out, openings_of, to_door, wall_of

# Measures come in centimetres: a hair more lets a row that fits exactly in.
_EPSILON = 1e-6
# The common kind the leftover becomes, when asked for.
_FLOOR_CODE = 'FLOOR'


@dataclass(frozen = True)
class _Frame:
    '''
        The plan seen along the aisles: where the box of the walls starts,
        how long it runs along the aisles and across them, and whether the
        aisles run along the plan's x axis.
    '''
    origin: Point
    along_m: float
    across_m: float
    along_x: bool

    def rect(
        self,
        along: tuple[float, float],
        across: tuple[float, float]
    ) -> tuple[float, float, float, float]:
        '''
            A rectangle of the frame on the plan: corner x, y, width, length.

            Args:
                along (tuple[float, float]): Where it starts along the aisles and how long.
                across (tuple[float, float]): Where it starts across them and how deep.
        '''
        if self.along_x:
            return (self.origin[0] + along[0], self.origin[1] + across[0], along[1], across[1])
        return (self.origin[0] + across[0], self.origin[1] + along[0], across[1], along[1])


@dataclass
class _Row:
    '''
        An aisle being proposed: where it starts across the frame, and its
        elements as (module along it, side, whether a floor zone, plan
        rectangle).
    '''
    across: float
    slots: list[tuple[int, int, bool, tuple]] = field(default_factory = list)


def _directions(
    ends: tuple[Point, Point],
    walls: list[Point]
) -> tuple[Point, Point]:
    '''
        Which way a wall runs, from vertex n to the next, and which way
        faces the inside of the warehouse, both of length one.

        Args:
            ends (tuple[Point, Point]): The wall's ends on the plan.
            walls (list[Point]): The walls on the plan.
    '''
    (start_x, start_y), (end_x, end_y) = ends
    length = math.dist(*ends)
    along = ((end_x - start_x) / length, (end_y - start_y) / length)
    inward = (-along[1], along[0])
    middle = ((start_x + end_x) / 2 + inward[0] * 0.05, (start_y + end_y) / 2 + inward[1] * 0.05)
    if not wms_geometry.contains_point(walls, middle):
        inward = (-inward[0], -inward[1])
    return along, inward


def _staging(
    warehouse: Warehouse,
    walls: list[Point],
    depth: float
) -> list[list[Point]]:
    '''
        The floor kept free in front of each loading door, as wide as the
        door and as deep as asked, on the inside of its wall.

        Args:
            warehouse (Warehouse): The warehouse.
            walls (list[Point]): The walls on the plan.
            depth (float): How deep, in metres.
    '''
    zones = []
    for row in openings_of(warehouse):
        ends = wall_of(walls, row.wall)
        if row.kind is not OpeningKind.LOADING_DOOR or ends is None or depth <= 0:
            continue
        along, inward = _directions(ends, walls)
        start = ends[0]
        door = [(start[0] + along[0] * offset, start[1] + along[1] * offset)
                for offset in (float(row.offset_m), float(row.offset_m) + float(row.width_m))]
        zones.append([*door, *[(x + inward[0] * depth, y + inward[1] * depth)
                               for x, y in reversed(door)]])
    return zones


def _modules(
    draft: LayoutDraftIn,
    frame: _Frame
) -> int:
    '''
        How many elements fit along an aisle, between the margins.

        Args:
            draft (LayoutDraftIn): What the generator was asked for.
            frame (_Frame): The plan along the aisles.
    '''
    return math.floor((frame.along_m - 2 * draft.wall_margin_m + _EPSILON)
                      / draft.element_width_m)


def _floor_row(
    draft: LayoutDraftIn,
    frame: _Frame,
    count: int
) -> _Row | None:
    '''
        What is left beside the last aisle, as floor zones on an aisle of
        their own, when an aisle and a row as deep as the elements fit in it.

        Args:
            draft (LayoutDraftIn): What the generator was asked for.
            frame (_Frame): The plan along the aisles.
            count (int): How many aisles of elements fit.
    '''
    margin, width = draft.wall_margin_m, draft.aisle_width_m
    start = margin + count * (width + 2 * draft.element_depth_m)
    left = frame.across_m - margin - start
    if not count or left + _EPSILON < width + draft.element_depth_m:
        return None
    row = _Row(across = start)
    row.slots.extend((k, 1, True, frame.rect((margin + k * draft.element_width_m,
                                              draft.element_width_m),
                                             (start + width, left - width)))
                     for k in range(_modules(draft, frame)))
    return row


def _arrange(
    draft: LayoutDraftIn,
    frame: _Frame,
    floor: bool
) -> list[_Row]:
    '''
        The aisles and their rows on the frame, before anything is left out.

        Args:
            draft (LayoutDraftIn): What the generator was asked for.
            frame (_Frame): The plan along the aisles.
            floor (bool): Whether what is left beside the last aisle becomes floor zones.
    '''
    margin, depth, module = draft.wall_margin_m, draft.element_depth_m, draft.element_width_m
    unit = draft.aisle_width_m + 2 * depth
    count = max(math.floor((frame.across_m - 2 * margin + _EPSILON) / unit), 0)
    rows = []
    for index in range(count):
        start = margin + index * unit + depth
        row = _Row(across = start)
        for side, across in enumerate((start - depth, start + draft.aisle_width_m)):
            row.slots.extend((k, side, False, frame.rect((margin + k * module, module),
                                                         (across, depth)))
                             for k in range(_modules(draft, frame)))
        rows.append(row)
    extra = _floor_row(draft, frame, count) if floor else None
    return rows + ([extra] if extra else [])


def _footprint(rect: tuple[float, float, float, float]) -> list[Point]:
    '''
        The corners of a plan rectangle.

        Args:
            rect (tuple): Corner x, y, width, length.
    '''
    return wms_geometry.rectangle((rect[0], rect[1]), (rect[2], rect[3]))


def _fit(
    rows: list[_Row],
    frame: _Frame,
    draft: LayoutDraftIn,
    keep_out: tuple[list[Point], list[list[Point]]]
) -> list[tuple[_Row, tuple, int]]:
    '''
        The aisles that keep elements once those out of the walls or on the
        free floor are left out, each running only as far as its elements.

        Args:
            rows (list[_Row]): The aisles as arranged.
            frame (_Frame): The plan along the aisles.
            draft (LayoutDraftIn): What the generator was asked for.
            keep_out (tuple): The walls, and the floor kept free.

        Returns:
            list[tuple[_Row, tuple, int]]: Each aisle, its plan rectangle and its first module.
    '''
    walls, zones = keep_out
    fitted = []
    for row in rows:
        row.slots = [slot for slot in row.slots
                     if wms_geometry.lies_within(_footprint(slot[3]), walls)
                     and not any(wms_geometry.overlap(_footprint(slot[3]), zone) for zone in zones)]
        if not row.slots:
            continue
        first = min(slot[0] for slot in row.slots)
        last = max(slot[0] for slot in row.slots)
        rect = frame.rect((draft.wall_margin_m + first * draft.element_width_m,
                           (last - first + 1) * draft.element_width_m),
                          (row.across, draft.aisle_width_m))
        if wms_geometry.lies_within(_footprint(rect), walls):
            fitted.append((row, rect, first))
    return fitted


def _orientations(
    warehouse: Warehouse,
    draft: LayoutDraftIn,
    floor: bool
) -> list[tuple[_Row, tuple, int]]:
    '''
        The aisles of the way that holds more elements, the longest wall
        first when both hold as many.

        Args:
            warehouse (Warehouse): The warehouse.
            draft (LayoutDraftIn): What the generator was asked for.
            floor (bool): Whether the leftover becomes floor zones.
    '''
    db = Session.object_session(warehouse)
    walls = walls_on_plan(warehouse, plan_of(db, warehouse))
    keep_out = (walls, _staging(warehouse, walls, draft.staging_depth_m))
    xs, ys = [x for x, _ in walls], [y for _, y in walls]
    origin, size = (min(xs), min(ys)), (max(xs) - min(xs), max(ys) - min(ys))
    best: list[tuple[_Row, tuple, int]] = []
    for along_x in (True, False):
        frame = _Frame(origin = origin, along_m = size[0] if along_x else size[1],
                       across_m = size[1] if along_x else size[0], along_x = along_x)
        fitted = _fit(_arrange(draft, frame, floor), frame, draft, keep_out)
        if sum(len(row.slots) for row, _, _ in fitted) > sum(len(row.slots) for row, _, _ in best):
            best = fitted
    return best


def _middle(rect: tuple[float, float, float, float]) -> Point:
    '''
        The middle of a plan rectangle.

        Args:
            rect (tuple): Corner x, y, width, length.
    '''
    return (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)


def _check_empty(warehouse: Warehouse) -> None:
    '''
        Refuses to propose a layout for a warehouse in use or one that
        already has aisles or elements: an existing layout is never touched.

        Args:
            warehouse (Warehouse): The warehouse.

        Raises:
            InvalidInputError: WAREHOUSE_IN_USE or LAYOUT_NOT_EMPTY.
    '''
    if warehouse.status is WarehouseStatus.IN_USE:
        raise InvalidInputError(detail = WmsError.WAREHOUSE_IN_USE.value)
    if warehouse_rows(warehouse, Aisle) or warehouse_rows(warehouse, Element):
        raise InvalidInputError(detail = LayoutError.LAYOUT_NOT_EMPTY.value)


def _elements_of(
    row: tuple[_Row, str, int],
    draft: LayoutDraftIn,
    kinds: tuple[ElementType, ElementType | None]
) -> list[ElementIn]:
    '''
        The elements of an aisle, odd on one side and even on the other by
        their module along it; a floor zone has one level.

        Args:
            row (tuple): The aisle, its key and its first module.
            draft (LayoutDraftIn): What the generator was asked for.
            kinds (tuple): The kind of the rows and the floor kind.
    '''
    aisle, key, first = row
    main, floor = kinds
    levels = [LevelIn(height_m = draft.level_height_m, capacity_pallets = draft.capacity_pallets,
                      capacity_weight_kg = draft.capacity_weight_kg)
              for _ in range(draft.levels if main.has_levels else 1)]
    return [ElementIn(element_type_id = (floor if is_floor else main).id, aisle_key = key,
                      number = 2 * (module - first) + side + 1, pos_x_m = place[0],
                      pos_y_m = place[1], width_m = place[2], length_m = place[3],
                      levels = [LevelIn(height_m = draft.level_height_m)] if is_floor else levels)
            for module, side, is_floor, place in aisle.slots]


def _layout_of(
    fitted: list[tuple[_Row, tuple, int]],
    draft: LayoutDraftIn,
    kinds: tuple[ElementType, ElementType | None],
    doors: list[Point]
) -> LayoutIn:
    '''
        The proposal as the editor loads it: aisles numbered from the
        nearest to a loading door (else in order across), with their elements.

        Args:
            fitted (list): Each aisle, its plan rectangle and its first module.
            draft (LayoutDraftIn): What the generator was asked for.
            kinds (tuple): The kind of the rows and the floor kind.
            doors (list[Point]): The loading doors on the plan.
    '''
    ordered = sorted(fitted, key = lambda one: (round(to_door(_middle(one[1]), doors), 3)
                                                if doors else 0, one[0].across))
    layout = LayoutIn()
    for number, (row, rect, first) in enumerate(ordered, 1):
        key = f'gen-{number}'
        layout.aisles.append(AisleIn(key = key, number = number, pos_x_m = rect[0],
                                     pos_y_m = rect[1], width_m = rect[2], length_m = rect[3],
                                     bay_m = draft.element_width_m))
        layout.elements.extend(_elements_of((row, key, first), draft, kinds))
    return layout


def propose_layout(
    db: Session,
    client: str,
    warehouse_id: int,
    draft: LayoutDraftIn
) -> LayoutIn:
    '''
        Proposes the layout of an empty warehouse being built, with its
        doors and windows as they are; nothing is saved.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            draft (LayoutDraftIn): The kind of element, its measures and the room kept free.

        Returns:
            LayoutIn: Aisles, elements and openings, ready to adjust and save.

        Raises:
            InvalidInputError: WAREHOUSE_IN_USE, LAYOUT_NOT_EMPTY or NOTHING_FITS.
            RegisterNotFoundError: ELEMENT_TYPE_NOT_FOUND.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    check_design(warehouse.facility_id)
    _check_empty(warehouse)
    types = client_types(db, client)
    main = find_type(types, draft.element_type_id)
    floor = next((kind for kind in types.values() if kind.code == _FLOOR_CODE), None)
    fitted = _orientations(warehouse, draft, draft.floor_zones and floor is not None)
    if not fitted:
        raise InvalidInputError(detail = LayoutError.NOTHING_FITS.value)
    walls = walls_on_plan(warehouse, plan_of(db, warehouse))
    openings = openings_of(warehouse)
    proposal = _layout_of(fitted, draft, (main, floor), door_points(openings, walls))
    proposal.openings = [OpeningIn(**opening_out(row).model_dump()) for row in openings]
    message = (f'Layout proposed for warehouse {warehouse.id} of {client}: '
               f'{len(proposal.aisles)} aisle(s), {len(proposal.elements)} element(s).')
    logger.info(message)
    return proposal
