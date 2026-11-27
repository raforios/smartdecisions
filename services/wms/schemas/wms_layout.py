'''
    WMS Schemas: the inside of a warehouse — its aisles, the elements that
    hold products (racks, shelves, pallets, floor areas),
    their levels, and the locations each level is.

    Inside a warehouse everything is drawn in metres on the warehouse's own
    plan: x along its longest wall, y across it, from the corner that holds
    the outline. The plan is fixed when the warehouse's layout is first read,
    so reshaping the walls never moves what stands inside.
'''
from enum import Enum

from pydantic import BaseModel, Field, model_validator

from schemas.wms import VersionHeader


MAX_LEVELS = 12


class LayoutError(str, Enum):
    '''
        Why a warehouse layout was refused.
    '''
    ELEMENT_TYPE_NOT_FOUND = 'ELEMENT_TYPE_NOT_FOUND'
    ELEMENT_TYPE_EXISTS = 'ELEMENT_TYPE_EXISTS'
    AISLE_NUMBER_REPEATED = 'AISLE_NUMBER_REPEATED'
    AISLE_NOT_IN_LAYOUT = 'AISLE_NOT_IN_LAYOUT'
    LOCATION_CODE_REPEATED = 'LOCATION_CODE_REPEATED'
    LAYOUT_OUTSIDE_WAREHOUSE = 'LAYOUT_OUTSIDE_WAREHOUSE'
    ELEMENTS_OVERLAP = 'ELEMENTS_OVERLAP'
    LEVELS_WITHOUT_TYPE_LEVELS = 'LEVELS_WITHOUT_TYPE_LEVELS'
    ELEMENT_HOLDS_STOCK = 'ELEMENT_HOLDS_STOCK'
    ELEMENT_HAS_HISTORY = 'ELEMENT_HAS_HISTORY'
    NOTHING_TO_LABEL = 'NOTHING_TO_LABEL'
    OPENING_OFF_WALL = 'OPENING_OFF_WALL'
    OPENINGS_OVERLAP = 'OPENINGS_OVERLAP'
    LAYOUT_NOT_EMPTY = 'LAYOUT_NOT_EMPTY'
    NOTHING_FITS = 'NOTHING_FITS'


class LayoutItem(str, Enum):
    '''
        What a change of a warehouse layout touched. Its own type, apart
        from the facility plan's: a PostgreSQL ENUM that exists is never
        altered by the tables created on startup.
    '''
    AISLE = 'AISLE'
    ELEMENT = 'ELEMENT'
    OPENING = 'OPENING'


class ItemAction(str, Enum):
    '''
        What a change of a warehouse layout did.
    '''
    CREATE = 'CREATE'
    MOVE = 'MOVE'
    RESIZE = 'RESIZE'
    RECODE = 'RECODE'
    UPDATE = 'UPDATE'
    DELETE = 'DELETE'


class OpeningKind(str, Enum):
    '''
        What opens a warehouse's wall: a loading door, for trucks and
        forklifts, the only one that makes the aisles near it come first; a
        door for people; or a window.
    '''
    LOADING_DOOR = 'LOADING_DOOR'
    STAFF_DOOR = 'STAFF_DOOR'
    WINDOW = 'WINDOW'


class PlanPoint(BaseModel):
    '''
        A point on the warehouse's plan, in metres.
    '''
    x: float
    y: float


class ElementTypeIn(BaseModel):
    '''
        A kind of element the client uses: rack, shelf, pallet on the
        floor, floor area, or one of its own.
    '''
    code: str = Field(..., min_length = 1, max_length = 20, pattern = r'^[A-Z0-9_]+$')
    name: str = Field(..., min_length = 1, max_length = 60)
    code_letter: str = Field(..., min_length = 1, max_length = 2, pattern = r'^[A-Z]{1,2}$',
                             description = 'Its letter in the location code (R in A1P3R5N2).')
    has_levels: bool = Field(..., description = 'Racks and shelves have levels; floors not.')
    color: str = Field(..., pattern = r'^#[0-9a-fA-F]{6}$', description = 'How the plan paints it.')


class ElementTypeChangeIn(BaseModel):
    '''
        What the client changes of a kind of element: its name, its letter
        and its colour. Whether it has levels stays.
    '''
    name: str = Field(..., min_length = 1, max_length = 60)
    code_letter: str = Field(..., min_length = 1, max_length = 2, pattern = r'^[A-Z]{1,2}$')
    color: str = Field(..., pattern = r'^#[0-9a-fA-F]{6}$')


class CodingIn(BaseModel):
    '''
        How a client codes its locations: the prefix
        of its aisles and of its levels and the separator between the parts;
        the numbers are sequential. With `P`, `N` and `-`: A1-P3-R5-N2.
    '''
    aisle_prefix: str = Field(..., pattern = r'^[A-Z]{1,5}$')
    level_prefix: str = Field(..., pattern = r'^[A-Z]{1,5}$')
    separator: str = Field(..., pattern = r'^[-._/]?$', description = 'Empty, or one of - . _ /')


class CodingOut(CodingIn):
    '''
        The client's coding, and whether it can still change: not once one
        of its warehouses is in use, its labels are printed.
    '''
    locked: bool


class ElementTypeOut(ElementTypeIn):
    '''
        A kind of element as stored.
    '''
    element_type_id: int


class ElementTypesResponse(BaseModel):
    '''
        The client's kinds of element.
    '''
    items: list[ElementTypeOut]


class AisleIn(BaseModel):
    '''
        An aisle of the warehouse: a strip of floor with its number (P3 in the
        codes) and a free name («Galletas», «Saldos»).
    '''
    key: str = Field(..., min_length = 1, max_length = 40,
                     description = 'Its id when it exists; any text for a new one.')
    number: int = Field(..., ge = 1, le = 999)
    name: str | None = Field(None, max_length = 60)
    pos_x_m: float = Field(..., description = 'Top-left corner before turning.')
    pos_y_m: float
    width_m: float = Field(..., gt = 0, description = 'Along the aisle, before turning.')
    length_m: float = Field(..., gt = 0, description = 'Across the aisle, before turning.')
    bay_m: float = Field(..., gt = 0, description = 'Length of a module along the aisle.')
    rotation_deg: float = Field(0, ge = -360, le = 360,
                                description = 'Turn around its centre, clockwise on the plan.')


class LevelIn(BaseModel):
    '''
        One level of an element: how high it is and what it holds.
    '''
    height_m: float = Field(..., gt = 0, le = 30)
    capacity_pallets: float | None = Field(None, ge = 0)
    capacity_weight_kg: float | None = Field(None, ge = 0)


class ElementIn(BaseModel):
    '''
        An element of the warehouse, placed on its plan. Each level is a
        location; an element without levels is one location.
    '''
    element_id: int | None = Field(None, description = 'Its id when it exists.')
    element_type_id: int
    aisle_key: str | None = Field(None, description = 'The key of the aisle it belongs to.')
    number: int = Field(..., ge = 1, le = 999)
    pos_x_m: float = Field(..., description = 'Top-left corner before turning.')
    pos_y_m: float
    width_m: float = Field(..., gt = 0)
    length_m: float = Field(..., gt = 0)
    rotation_deg: float = Field(0, ge = -360, le = 360,
                                description = 'Turn around its centre, clockwise on the plan.')
    levels: list[LevelIn] = Field(..., min_length = 1, max_length = MAX_LEVELS)


class OpeningIn(BaseModel):
    '''
        A door or window on one of the warehouse's walls: the wall that runs
        from its vertex n to the next (the last to the first), how far from
        vertex n it starts, and its measures. A window also says how high
        its sill is; a door starts at the floor.
    '''
    opening_id: int | None = Field(None, description = 'Its id when it exists.')
    kind: OpeningKind
    name: str | None = Field(None, max_length = 60)
    wall: int = Field(..., ge = 1, description = 'The wall from vertex n to the next.')
    offset_m: float = Field(..., ge = 0, description = 'From vertex n to where it starts.')
    width_m: float = Field(..., gt = 0, le = 50)
    height_m: float = Field(..., gt = 0, le = 30)
    sill_m: float | None = Field(None, ge = 0, le = 30,
                                 description = 'Only a window: how high its sill is.')

    @model_validator(mode = 'after')
    def _sill_only_for_windows(self) -> 'OpeningIn':
        '''
            A window needs its sill; a door has none.
        '''
        if (self.kind is OpeningKind.WINDOW) != (self.sill_m is not None):
            raise ValueError('sill_m is required for a window and not allowed for a door')
        return self


class LayoutIn(BaseModel):
    '''
        The whole inside of a warehouse, as the designer leaves it.
    '''
    aisles: list[AisleIn] = Field(default_factory = list)
    elements: list[ElementIn] = Field(default_factory = list)
    openings: list[OpeningIn] = Field(default_factory = list)
    note: str | None = Field(None, max_length = 200, description = 'Why the layout changed.')


class LayoutDraftIn(BaseModel):
    '''
        What the generator needs to propose the layout of an empty warehouse:
        one kind of element with its measures, levels and capacity, the
        width of the aisles, the room kept free along the walls and in front
        of each loading door (where unloads wait before going in), and
        whether what is left becomes floor zones.
    '''
    element_type_id: int
    element_width_m: float = Field(..., gt = 0, le = 50, description = 'Along the aisle: a module.')
    element_depth_m: float = Field(..., gt = 0, le = 20, description = 'Across the aisle.')
    levels: int = Field(..., ge = 1, le = MAX_LEVELS)
    level_height_m: float = Field(..., gt = 0, le = 30)
    capacity_pallets: float | None = Field(None, ge = 0)
    capacity_weight_kg: float | None = Field(None, ge = 0)
    aisle_width_m: float = Field(..., gt = 0, le = 30)
    wall_margin_m: float = Field(..., ge = 0, le = 30, description = 'Free along every wall.')
    staging_depth_m: float = Field(..., ge = 0, le = 60,
                                   description = 'Free in front of each loading door.')
    floor_zones: bool = Field(False, description = 'What is left beside the last aisle, as '
                                                   'floor zones on an aisle of its own.')


class AisleOut(BaseModel):
    '''
        An aisle as stored.
    '''
    aisle_id: int
    number: int
    name: str | None
    pos_x_m: float
    pos_y_m: float
    width_m: float
    length_m: float
    bay_m: float
    rotation_deg: float
    priority: int | None = Field(None, description = '1 for the nearest to a loading door; '
                                                     'none without loading doors, and in '
                                                     'the versions.')


class OpeningOut(OpeningIn):
    '''
        A door or window as stored.
    '''
    opening_id: int


class LocationOut(BaseModel):
    '''
        One level of an element: a place that holds products, with its code
        (changes when the element moves) and its label id (never changes).
    '''
    level: int
    code: str
    label_id: str
    height_m: float
    capacity_pallets: float | None
    capacity_weight_kg: float | None


class ElementOut(BaseModel):
    '''
        An element as stored, with its code and its locations.
    '''
    element_id: int
    element_type_id: int
    aisle_id: int | None
    number: int
    code: str
    pos_x_m: float
    pos_y_m: float
    width_m: float
    length_m: float
    rotation_deg: float
    height_m: float = Field(..., description = 'The sum of its levels.')
    locations: list[LocationOut]


class WarehousePlan(BaseModel):
    '''
        The warehouse's own plan: its walls in metres and the box that holds
        them.
    '''
    width_m: float
    length_m: float
    outline: list[PlanPoint]


class LayoutOut(BaseModel):
    '''
        The inside of a warehouse.
    '''
    warehouse_id: int
    code: str
    plan: WarehousePlan
    aisles: list[AisleOut]
    elements: list[ElementOut]
    openings: list[OpeningOut]


class LayoutItemChange(BaseModel):
    '''
        One change of a warehouse layout version.
    '''
    entity: LayoutItem
    entity_id: int
    action: ItemAction
    old_code: str | None
    new_code: str | None


class WarehouseLayoutVersionOut(VersionHeader):
    '''
        One saved version of a warehouse's layout: each change, and the
        aisles, elements, doors and windows as they were.
    '''
    changes: list[LayoutItemChange]
    aisles: list[AisleOut]
    elements: list[ElementOut]
    openings: list[OpeningOut]


class WarehouseLayoutVersionsResponse(BaseModel):
    '''
        The versions of a warehouse's layout, the latest first.
    '''
    items: list[WarehouseLayoutVersionOut]


class LabelFormat(str, Enum):
    '''
        How the labels of the locations are printed:
        one per thermal label, several on an A4 sheet, or one per large page
        for a sign maker.
    '''
    THERMAL = 'THERMAL'
    SHEET = 'SHEET'
    SIGN = 'SIGN'


class LabelsIn(BaseModel):
    '''
        Which locations of a warehouse get their labels: every one, those of
        some elements, or those of an aisle.
    '''
    label_format: LabelFormat
    element_ids: list[int] | None = Field(None, min_length = 1,
                                          description = 'Only these elements; by default all.')
    aisle_id: int | None = Field(None, ge = 1, description = 'Only the elements of this aisle.')
    note: str | None = Field(None, max_length = 40,
                             description = 'A short text printed beside the aisle\'s name: the '
                                           'portal says whether the warehouse is for sale.')


class LabelsOut(BaseModel):
    '''
        The PDF with the labels, stored through FILES for the caller to
        download, and how many labels it holds.
    '''
    file_key: str
    labels: int
