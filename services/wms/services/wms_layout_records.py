'''
    The pieces of a warehouse's layout the other modules read: the kinds of
    element a client uses, the warehouse's own plan, the codes of elements
    and locations, and how each row is answered.
'''
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from core.logger_config import custom_logger as logger
from models.wms import Warehouse
from models.wms_layout import Aisle, Element, ElementLevel, ElementType, WarehousePlan
from schemas.wms import WmsError
from schemas.wms_layout import (
    AisleIn,
    AisleOut,
    ElementIn,
    ElementOut,
    ElementTypeChangeIn,
    ElementTypeIn,
    ElementTypeOut,
    ElementTypesResponse,
    LayoutError,
    LocationOut,
    PlanPoint
)
from schemas.wms_layout import WarehousePlan as WarehousePlanOut
from services import wms_geometry
from services.wms import vertices_of
from services.wms_coding import Codes, client_in_use, coding_of

# The kinds of element every client starts with; each client adds its own.
STARTER_TYPES = (
    ElementTypeIn(code = 'RACK', name = 'Rack', code_letter = 'R', has_levels = True,
                  color = '#2f6fb5'),
    ElementTypeIn(code = 'SHELF', name = 'Estante', code_letter = 'E', has_levels = True,
                  color = '#12796f'),
    ElementTypeIn(code = 'PALLET', name = 'Palet en piso', code_letter = 'T', has_levels = False,
                  color = '#a06a12'),
    ElementTypeIn(code = 'FLOOR', name = 'Piso', code_letter = 'Z', has_levels = False,
                  color = '#6b7590'),
)


def _type_out(row: ElementType) -> ElementTypeOut:
    '''
        A kind of element as the API answers it.

        Args:
            row (ElementType): The row.
    '''
    return ElementTypeOut(element_type_id = row.id, code = row.code, name = row.name,
                          code_letter = row.code_letter, has_levels = row.has_levels,
                          color = row.color)


def client_types(
    db: Session,
    client: str
) -> dict[int, ElementType]:
    '''
        The client's kinds of element by id; the starter ones the first time.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            dict[int, ElementType]: Its kinds of element.
    '''
    rows = db.scalars(select(ElementType).where(ElementType.client == client)).all()
    if not rows:
        rows = [ElementType(client = client, **starter.model_dump()) for starter in STARTER_TYPES]
        db.add_all(rows)
        db.flush()
        message = f'Starter element types created for {client}.'
        logger.info(message)
    return {row.id: row for row in rows}


def list_element_types(
    db: Session,
    client: str
) -> ElementTypesResponse:
    '''
        The client's kinds of element, by code.

        Args:
            db (Session): The database session.
            client (str): The company the token names.

        Returns:
            ElementTypesResponse: Each kind.
    '''
    rows = sorted(client_types(db, client).values(), key = lambda row: row.code)
    return ElementTypesResponse(items = [_type_out(row) for row in rows])


def create_element_type(
    db: Session,
    client: str,
    data: ElementTypeIn
) -> ElementTypeOut:
    '''
        Adds a kind of element of the client's own.

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            data (ElementTypeIn): The kind.

        Returns:
            ElementTypeOut: The kind as stored.

        Raises:
            RegisterAlreadyExistsError: ELEMENT_TYPE_EXISTS when its code or
                its letter is taken.
    '''
    taken = [row for row in client_types(db, client).values()
             if data.code == row.code or data.code_letter == row.code_letter]
    if taken:
        raise RegisterAlreadyExistsError(detail = LayoutError.ELEMENT_TYPE_EXISTS.value)
    row = ElementType(client = client, **data.model_dump())
    db.add(row)
    db.flush()
    return _type_out(row)


def change_element_type(
    db: Session,
    client: str,
    element_type_id: int,
    data: ElementTypeChangeIn
) -> ElementTypeOut:
    '''
        Renames a kind of element, changes its colour or, while none of the
        client's warehouses is in use, its letter (each client codes its own
        elements, the starter ones included).

        Args:
            db (Session): The database session.
            client (str): The company the token names.
            element_type_id (int): The kind.
            data (ElementTypeChangeIn): Its name, letter and colour.

        Returns:
            ElementTypeOut: The kind as stored.

        Raises:
            InvalidInputError: CODE_LOCKED for a new letter once a warehouse is in use.
            RegisterAlreadyExistsError: ELEMENT_TYPE_EXISTS when the letter is taken.
            RegisterNotFoundError: ELEMENT_TYPE_NOT_FOUND.
    '''
    types = client_types(db, client)
    row = find_type(types, element_type_id)
    if data.code_letter != row.code_letter:
        if client_in_use(db, client):
            raise InvalidInputError(detail = WmsError.CODE_LOCKED.value)
        if any(one.code_letter == data.code_letter for one in types.values()):
            raise RegisterAlreadyExistsError(detail = LayoutError.ELEMENT_TYPE_EXISTS.value)
    row.name = data.name
    row.code_letter = data.code_letter
    row.color = data.color
    db.flush()
    message = f'{client} changed element type {row.code}: letter {row.code_letter}.'
    logger.info(message)
    return _type_out(row)


def plan_of(
    db: Session,
    warehouse: Warehouse
) -> wms_geometry.PlanFrame:
    '''
        The warehouse's own plan, fixed the first time it is asked for.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse, with its walls.

        Returns:
            PlanFrame: Its origin and angle.
    '''
    row = db.scalar(select(WarehousePlan).where(WarehousePlan.warehouse_id == warehouse.id))
    if row is None:
        frame = wms_geometry.plan_frame(vertices_of(warehouse.vertices))
        row = WarehousePlan(warehouse_id = warehouse.id, origin_lat = round(frame.origin[0], 7),
                            origin_lng = round(frame.origin[1], 7),
                            angle_deg = round(frame.angle_deg, 6))
        db.add(row)
        db.flush()
    return wms_geometry.PlanFrame(origin = (float(row.origin_lat), float(row.origin_lng)),
                                  angle_deg = float(row.angle_deg))


def walls_on_plan(
    warehouse: Warehouse,
    frame: wms_geometry.PlanFrame
) -> list[wms_geometry.Point]:
    '''
        The warehouse's walls on its own plan.

        Args:
            warehouse (Warehouse): The warehouse, with its walls.
            frame (PlanFrame): Its plan.

        Returns:
            list[Point]: The walls in metres.
    '''
    return wms_geometry.to_plan(vertices_of(warehouse.vertices), frame)


def plan_out(walls: list[wms_geometry.Point]) -> WarehousePlanOut:
    '''
        The warehouse's plan as the API answers it.

        Args:
            walls (list[Point]): The walls on the plan.
    '''
    return WarehousePlanOut(
        width_m = round(max(x for x, _ in walls), 2), length_m = round(max(y for _, y in walls), 2),
        outline = [PlanPoint(x = round(x, 2), y = round(y, 2)) for x, y in walls])


def aisle_out(
    row: Aisle,
    priority: int | None = None
) -> AisleOut:
    '''
        An aisle as the API answers it.

        Args:
            row (Aisle): The row (or its copy in a version).
            priority (int | None): Its place by nearness to a loading door, when known.
    '''
    return AisleOut(aisle_id = getattr(row, 'aisle_id', None) or row.id, number = row.number,
                    name = row.name, pos_x_m = float(row.pos_x_m), pos_y_m = float(row.pos_y_m),
                    width_m = float(row.width_m), length_m = float(row.length_m),
                    bay_m = float(row.bay_m), rotation_deg = float(row.rotation_deg or 0),
                    priority = priority)


def element_out(
    row: Element,
    code: str,
    has_levels: bool,
    codes: Codes
) -> ElementOut:
    '''
        An element as the API answers it, with its locations.

        Args:
            row (Element): The row (or its copy in a version).
            code (str): Its code.
            has_levels (bool): Whether its kind has levels.
            codes (Codes): The client's coding.
    '''
    levels: list[ElementLevel] = list(row.levels)
    return ElementOut(
        element_id = getattr(row, 'element_id', None) or row.id,
        element_type_id = row.element_type_id, aisle_id = row.aisle_id, number = row.number,
        code = code, pos_x_m = float(row.pos_x_m), pos_y_m = float(row.pos_y_m),
        width_m = float(row.width_m), length_m = float(row.length_m),
        rotation_deg = float(row.rotation_deg or 0),
        height_m = round(sum(float(level.height_m) for level in levels), 2),
        locations = [LocationOut(
            level = level.level, code = codes.location(code, has_levels, level.level),
            label_id = level.label_id, height_m = float(level.height_m),
            capacity_pallets = (None if level.capacity_pallets is None
                                else float(level.capacity_pallets)),
            capacity_weight_kg = (None if level.capacity_weight_kg is None
                                  else float(level.capacity_weight_kg))
        ) for level in levels])


def find_type(
    types: dict[int, ElementType],
    element_type_id: int
) -> ElementType:
    '''
        One of the client's kinds of element.

        Args:
            types (dict[int, ElementType]): The client's kinds by id.
            element_type_id (int): The kind asked for.

        Raises:
            RegisterNotFoundError: ELEMENT_TYPE_NOT_FOUND, also for another client's.
    '''
    if element_type_id not in types:
        raise RegisterNotFoundError(detail = LayoutError.ELEMENT_TYPE_NOT_FOUND.value)
    return types[element_type_id]

@dataclass(frozen = True)
class LayoutState:
    '''
        What a layout says about each aisle, element, door and window, to
        tell what a save changed: per id, the code and what was placed.
    '''
    aisles: dict[int, tuple]
    elements: dict[int, tuple]
    openings: dict[int, tuple]


def warehouse_rows(
    warehouse: Warehouse,
    model: type
) -> list:
    '''
        The rows of a model that belong to the warehouse, in the session.

        Args:
            warehouse (Warehouse): The warehouse.
            model (type): Aisle or Element.
    '''
    session = Session.object_session(warehouse)
    return list(session.scalars(select(model).where(model.warehouse_id == warehouse.id)).all())


def codes_of(
    warehouse: Warehouse,
    types: dict[int, ElementType]
) -> dict[int, str]:
    '''
        The code of every element of the warehouse, by id.

        Args:
            warehouse (Warehouse): The warehouse.
            types (dict[int, ElementType]): The client's kinds by id.
    '''
    codes = coding_of(Session.object_session(warehouse), warehouse.facility.client)
    return {row.id: codes.element(warehouse.code, types[row.element_type_id].code_letter,
                                  row.number, row.aisle.number if row.aisle else None)
            for row in warehouse_rows(warehouse, Element)}


def layout_fits(
    db: Session,
    warehouse: Warehouse,
    outline: list[tuple[float, float]]
) -> bool:
    '''
        Whether every aisle and element would still lie within these walls.

        Args:
            db (Session): The database session.
            warehouse (Warehouse): The warehouse.
            outline (list[tuple[float, float]]): The walls as (lat, lng).

        Returns:
            bool: True when nothing would be left out (or there is nothing inside).
    '''
    rows = [*warehouse_rows(warehouse, Aisle), *warehouse_rows(warehouse, Element)]
    if not rows:
        return True
    walls = wms_geometry.to_plan(outline, plan_of(db, warehouse))
    return all(wms_geometry.lies_within(footprint(row), walls) for row in rows)


def footprint(item: Aisle | Element | AisleIn | ElementIn) -> list[wms_geometry.Point]:
    '''
        The floor an aisle or element covers on the plan, turned as it stands.

        Args:
            item (Aisle | Element | AisleIn | ElementIn): A row or what was received.
    '''
    return wms_geometry.rectangle((float(item.pos_x_m), float(item.pos_y_m)),
                                  (float(item.width_m), float(item.length_m)),
                                  float(item.rotation_deg or 0))
