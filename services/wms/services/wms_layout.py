'''
    The inside of a warehouse: its aisles and elements on its own plan.

    The designer saves the whole layout at once, as the warehouse already
    stands, with the doors and windows on its walls. Every aisle and
    element must lie within the walls; elements share
    no floor with each other nor with an aisle (aisles may cross, as a
    transversal aisle does); no two locations get the same code. Each level
    keeps its label id while the element exists, so labels already printed
    still lead to it after it moves. Every save that changes something
    writes a version of the layout.
'''
import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError
from core.logger_config import custom_logger as logger
from models.wms import Warehouse
from models.wms_layout import Aisle, Element, ElementLevel, ElementType
from models.wms_stock import Movement
from schemas.wms import WarehouseStatus
from schemas.wms_layout import AisleIn, ElementIn, LayoutError, LayoutIn, LayoutOut
from services import wms_geometry, wms_layout_history, wms_openings
from services.wms_purge import purge_levels
from services.wms_stock import holdings
from services.wms import find_warehouse
from services.wms_members import check_design
from services.wms_placement import run_waiting
from services.wms_coding import coding_of
from services.wms_layout_records import (
    LayoutState,
    aisle_out,
    client_types,
    codes_of,
    element_out,
    find_type,
    footprint,
    plan_of,
    plan_out,
    walls_on_plan,
    warehouse_rows
)


def _aisles(warehouse: Warehouse) -> list[Aisle]:
    '''
        The warehouse's aisles, by number.

        Args:
            warehouse (Warehouse): The warehouse.
    '''
    return sorted(warehouse_rows(warehouse, Aisle), key = lambda row: row.number)


def _state(
    warehouse: Warehouse,
    types: dict[int, ElementType]
) -> LayoutState:
    '''
        What the layout holds now, to compare after a save.

        Args:
            warehouse (Warehouse): The warehouse.
            types (dict[int, ElementType]): The client's kinds by id.
    '''
    codes = codes_of(warehouse, types)
    coding = coding_of(Session.object_session(warehouse), warehouse.facility.client)
    return LayoutState(
        aisles = {row.id: (coding.aisle(warehouse.code, row.number), row.name,
                           (float(row.pos_x_m), float(row.pos_y_m), float(row.rotation_deg or 0)),
                           (float(row.width_m), float(row.length_m), float(row.bay_m)))
                  for row in _aisles(warehouse)},
        elements = {row.id: (codes[row.id], row.element_type_id,
                             (float(row.pos_x_m), float(row.pos_y_m), float(row.rotation_deg or 0)),
                             (float(row.width_m), float(row.length_m),
                              tuple((float(level.height_m), level.capacity_pallets,
                                     level.capacity_weight_kg) for level in row.levels)))
                    for row in warehouse_rows(warehouse, Element)},
        openings = {row.id: (None, (row.kind, row.name), (row.wall, float(row.offset_m)),
                             (float(row.width_m), float(row.height_m),
                              None if row.sill_m is None else float(row.sill_m)))
                    for row in wms_openings.openings_of(warehouse)}
    )


def layout_out(
    db: Session,
    warehouse: Warehouse,
    types: dict[int, ElementType]
) -> LayoutOut:
    '''
        The inside of a warehouse as the API answers it.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            types (dict[int, ElementType]): The client's kinds by id.
    '''
    walls = walls_on_plan(warehouse, plan_of(db, warehouse))
    codes = codes_of(warehouse, types)
    coding = coding_of(db, warehouse.facility.client)
    elements = sorted(warehouse_rows(warehouse, Element), key = lambda row: codes[row.id])
    openings = wms_openings.openings_of(warehouse)
    aisles = _aisles(warehouse)
    priorities = wms_openings.aisle_priorities(aisles, wms_openings.door_points(openings, walls))
    return LayoutOut(
        warehouse_id = warehouse.id, code = warehouse.code, plan = plan_out(walls),
        aisles = [aisle_out(row, priorities.get(row.id)) for row in aisles],
        elements = [element_out(row, codes[row.id], types[row.element_type_id].has_levels, coding)
                    for row in elements],
        openings = [wms_openings.opening_out(row) for row in openings])


def get_layout(
    db: Session,
    client: str,
    warehouse_id: int
) -> LayoutOut:
    '''
        The inside of one of the client's warehouses.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.

        Returns:
            LayoutOut: Its plan, aisles and elements.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    return layout_out(db, warehouse, client_types(db, client))


def _refuse(error: LayoutError) -> None:
    '''
        Stops the save with the layout's reason.

        Args:
            error (LayoutError): Why.

        Raises:
            InvalidInputError: Always.
    '''
    raise InvalidInputError(detail = error.value)


def _check(
    warehouse: Warehouse,
    data: LayoutIn,
    walls: list[wms_geometry.Point],
    types: dict[int, ElementType]
) -> None:
    '''
        Refuses a layout that does not fit the warehouse as it stands.

        Args:
            warehouse (Warehouse): The warehouse.
            data (LayoutIn): The layout received.
            walls (list[Point]): The walls on the plan.
            types (dict[int, ElementType]): The client's kinds by id.

        Raises:
            InvalidInputError: Its LayoutError, also of the doors and windows.
            RegisterNotFoundError: ELEMENT_TYPE_NOT_FOUND.
    '''
    numbers = {aisle.key: aisle.number for aisle in data.aisles}
    if len(numbers) != len(data.aisles) or len(set(numbers.values())) != len(numbers):
        _refuse(LayoutError.AISLE_NUMBER_REPEATED)
    codes = set()
    coding = coding_of(Session.object_session(warehouse), warehouse.facility.client)
    for element in data.elements:
        kind = find_type(types, element.element_type_id)
        if element.aisle_key is not None and element.aisle_key not in numbers:
            _refuse(LayoutError.AISLE_NOT_IN_LAYOUT)
        if not kind.has_levels and len(element.levels) > 1:
            _refuse(LayoutError.LEVELS_WITHOUT_TYPE_LEVELS)
        codes.add(coding.element(warehouse.code, kind.code_letter, element.number,
                                 numbers.get(element.aisle_key)))
    if len(codes) != len(data.elements):
        _refuse(LayoutError.LOCATION_CODE_REPEATED)
    footprints = [footprint(item) for item in [*data.aisles, *data.elements]]
    if not all(wms_geometry.lies_within(footprint, walls) for footprint in footprints):
        _refuse(LayoutError.LAYOUT_OUTSIDE_WAREHOUSE)
    aisles, elements = footprints[:len(data.aisles)], footprints[len(data.aisles):]
    for index, element in enumerate(elements):
        if any(wms_geometry.overlap(element, other) for other in [*elements[index + 1:], *aisles]):
            _refuse(LayoutError.ELEMENTS_OVERLAP)
    wms_openings.check_openings(data.openings, walls)


def _place(
    row: Aisle | Element,
    item: AisleIn | ElementIn
) -> None:
    '''
        Writes where an aisle or element stands and its size.

        Args:
            row (Aisle | Element): The row.
            item (AisleIn | ElementIn): What was received.
    '''
    row.pos_x_m, row.pos_y_m = item.pos_x_m, item.pos_y_m
    row.width_m, row.length_m = item.width_m, item.length_m
    row.rotation_deg = item.rotation_deg


def _save_aisles(
    db: Session,
    warehouse: Warehouse,
    data: LayoutIn
) -> dict[str, Aisle]:
    '''
        Writes the aisles received; those left out are removed afterwards.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            data (LayoutIn): The layout received.

        Returns:
            dict[str, Aisle]: Each aisle by the key it was received with.
    '''
    existing = {str(row.id): row for row in _aisles(warehouse)}
    # Numbers out of the way first: two aisles may swap them in one save.
    for index, row in enumerate(existing.values()):
        row.number = -(index + 1)
    db.flush()
    by_key = {}
    for item in data.aisles:
        row = existing.get(item.key) or Aisle(warehouse_id = warehouse.id)
        row.number, row.name, row.bay_m = item.number, item.name, item.bay_m
        _place(row, item)
        db.add(row)
        by_key[item.key] = row
    db.flush()
    return by_key


def _drop_levels(
    db: Session,
    warehouse: Warehouse,
    levels: list[ElementLevel]
) -> None:
    '''
        Clears the way to remove some locations. In a warehouse being built
        whatever points to them goes with them; in one in use, a location
        that holds stock or has history stays.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            levels (list[ElementLevel]): The locations to remove.

        Raises:
            InvalidInputError: ELEMENT_HOLDS_STOCK or ELEMENT_HAS_HISTORY.
    '''
    level_ids = [level.id for level in levels if level.id]
    if not level_ids:
        return
    if warehouse.status is not WarehouseStatus.IN_USE:
        purge_levels(db, level_ids)
        return
    if holdings(db, level_ids):
        _refuse(LayoutError.ELEMENT_HOLDS_STOCK)
    if db.scalar(select(Movement.id).where(or_(Movement.from_level_id.in_(level_ids),
                                               Movement.to_level_id.in_(level_ids)))):
        _refuse(LayoutError.ELEMENT_HAS_HISTORY)


def _save_levels(
    db: Session,
    warehouse: Warehouse,
    row: Element,
    item: ElementIn
) -> None:
    '''
        Writes the levels of an element in place: level n keeps its row and
        its label; levels left out are removed.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            row (Element): The element.
            item (ElementIn): What was received.
    '''
    existing = {level.level: level for level in row.levels}
    for index, level in enumerate(item.levels):
        stored = existing.pop(index + 1, None)
        if stored is None:
            stored = ElementLevel(level = index + 1, label_id = str(uuid.uuid4()))
            row.levels.append(stored)
        stored.height_m = level.height_m
        stored.capacity_pallets = level.capacity_pallets
        stored.capacity_weight_kg = level.capacity_weight_kg
    left_out = list(existing.values())
    _drop_levels(db, warehouse, left_out)
    for level in left_out:
        row.levels.remove(level)


def _save_elements(
    db: Session,
    warehouse: Warehouse,
    data: LayoutIn,
    aisles: dict[str, Aisle],
    user: str
) -> None:
    '''
        Writes the elements received and removes those left out.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            data (LayoutIn): The layout received.
            aisles (dict[str, Aisle]): The aisles by key.
            user (str): Who saves.
    '''
    existing = {row.id: row for row in warehouse_rows(warehouse, Element)}
    kept = set()
    for item in data.elements:
        row = existing.get(item.element_id) or Element(warehouse_id = warehouse.id,
                                                       created_by = user)
        row.element_type_id, row.number = item.element_type_id, item.number
        row.aisle = aisles.get(item.aisle_key) if item.aisle_key else None
        _place(row, item)
        db.add(row)
        db.flush()
        _save_levels(db, warehouse, row, item)
        kept.add(row.id)
    for element_id, row in existing.items():
        if element_id not in kept:
            _drop_levels(db, warehouse, list(row.levels))
            db.delete(row)
    db.flush()


def save_layout(
    db: Session,
    client: str,
    warehouse_id: int,
    data: LayoutIn,
    user: str
) -> LayoutOut:
    '''
        Saves the whole inside of a warehouse and records what changed; in
        a warehouse in use, what waited for room runs on what it gained.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            warehouse_id (int): The warehouse.
            data (LayoutIn): Its aisles, elements, doors and windows, and why.
            user (str): Who saves.

        Returns:
            LayoutOut: The layout as stored.
    '''
    warehouse = find_warehouse(db, client, warehouse_id)
    check_design(warehouse.facility_id)
    types = client_types(db, client)
    _check(warehouse, data, walls_on_plan(warehouse, plan_of(db, warehouse)), types)
    before = _state(warehouse, types)
    aisles = _save_aisles(db, warehouse, data)
    _save_elements(db, warehouse, data, aisles, user)
    wms_openings.save_openings(db, warehouse, data.openings)
    for row in _aisles(warehouse):
        if row not in aisles.values():
            db.delete(row)
    db.flush()
    db.expire_all()
    after = _state(warehouse, types)
    changes = wms_layout_history.changes_between(before, after)
    # History only for a warehouse in use.
    if changes and warehouse.status is WarehouseStatus.IN_USE:
        wms_layout_history.record_version(db, warehouse, wms_layout_history.Author(data.note, user),
                                          changes)
        # The room it gained takes what was waiting for room.
        run_waiting(db, client, warehouse.id, user)
    message = f'{user} saved the layout of warehouse {warehouse.id}: {len(changes)} change(s).'
    logger.info(message)
    return layout_out(db, warehouse, types)
