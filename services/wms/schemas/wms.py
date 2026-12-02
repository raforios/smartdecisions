'''
    WMS Schemas: what the layout endpoints receive and answer, and the codes
    the service answers with.

    The service returns data and stable codes, never text: the portal and
    VENDER translate them. Measures derived from an outline (surface,
    perimeter, sides) are never stored: they come with every answer.
'''
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator

# The portal asks for the number of vertices beforehand within these bounds.
MAX_VERTICES = 50

# A warehouse code the client writes: letters and digits,
# no spaces, up to ten; it starts every location code of the warehouse.
WAREHOUSE_CODE = r'^[A-Z0-9]{1,10}$'


class ParameterType(str, Enum):
    '''
        How a business value of docs/parametros.md is read.
    '''
    NUMBER = 'NUMBER'
    TEXT = 'TEXT'
    LIST = 'LIST'


def as_upper(value: object) -> object:
    '''
        Text in capitals, without surrounding spaces; anything else as it came.

        Args:
            value (object): What arrived.
    '''
    return value.strip().upper() if isinstance(value, str) else value


class WmsError(str, Enum):
    '''
        Why a layout request was refused.
    '''
    FACILITY_NOT_FOUND = 'FACILITY_NOT_FOUND'
    FACILITY_CODE_EXISTS = 'FACILITY_CODE_EXISTS'
    WAREHOUSE_NOT_FOUND = 'WAREHOUSE_NOT_FOUND'
    TOO_FEW_VERTICES = 'TOO_FEW_VERTICES'
    OUTLINE_CROSSES_ITSELF = 'OUTLINE_CROSSES_ITSELF'
    OUTLINE_WITHOUT_SURFACE = 'OUTLINE_WITHOUT_SURFACE'
    WAREHOUSE_OUTSIDE_SITE = 'WAREHOUSE_OUTSIDE_SITE'
    WAREHOUSES_OVERLAP = 'WAREHOUSES_OVERLAP'
    WAREHOUSE_IN_USE = 'WAREHOUSE_IN_USE'
    FACILITY_IN_USE = 'FACILITY_IN_USE'
    WAREHOUSE_CODE_EXISTS = 'WAREHOUSE_CODE_EXISTS'
    CODE_LOCKED = 'CODE_LOCKED'
    WAREHOUSE_NOT_EMPTY = 'WAREHOUSE_NOT_EMPTY'
    USER_IN_OTHER_FACILITY = 'USER_IN_OTHER_FACILITY'
    MEMBER_NOT_FOUND = 'MEMBER_NOT_FOUND'
    DESIGN_NOT_ALLOWED = 'DESIGN_NOT_ALLOWED'
    VENDER_WAREHOUSE_NOT_FOUND = 'VENDER_WAREHOUSE_NOT_FOUND'
    VENDER_WAREHOUSE_TAKEN = 'VENDER_WAREHOUSE_TAKEN'
    VENDER_WAREHOUSE_REQUIRED = 'VENDER_WAREHOUSE_REQUIRED'
    WAREHOUSE_NOT_IN_USE = 'WAREHOUSE_NOT_IN_USE'
    DOMAIN_NOT_ALLOWED = 'DOMAIN_NOT_ALLOWED'
    TENANT_EXISTS = 'TENANT_EXISTS'
    SUBDOMAIN_TAKEN = 'SUBDOMAIN_TAKEN'
    DATABASE_EXISTS = 'DATABASE_EXISTS'


class FacilityRole(str, Enum):
    '''
        What a user does in a facility: the person in charge, who also designs its layout, or
        an operator, who receives, places and dispatches. The company's
        managers (ADMIN and MANAGER in AUTH) see every facility.
    '''
    RESPONSIBLE = 'RESPONSIBLE'
    OPERATOR = 'OPERATOR'


class MemberIn(BaseModel):
    '''
        A user of AUTH given a role in a facility. A user works in one
        facility at a time.
    '''
    user_email: str = Field(..., min_length = 3, max_length = 120, pattern = r'^[^@\s]+@[^@\s]+$')
    role: FacilityRole


class MemberOut(MemberIn):
    '''
        A member of a facility.
    '''
    facility_id: int
    created_by: str | None
    created_at: datetime


class MembersResponse(BaseModel):
    '''
        The members of a facility, by e-mail.
    '''
    items: list[MemberOut]


class Brand(str, Enum):
    '''
        How the portal looks for a company: BearSoft's own, or VENDER's for
        the companies that come through VENDER.
    '''
    BEARSOFT = 'BEARSOFT'
    VENDER = 'VENDER'


class CallerOut(BaseModel):
    '''
        Who is calling and what they see: every facility (a manager of the
        company) or the one they work in, with their role there, and how
        the portal looks for their company.
    '''
    email: str
    sees_all: bool
    facility_id: int | None
    facility_role: FacilityRole | None
    brand: Brand


class WarehouseStatus(str, Enum):
    '''
        Whether a warehouse is still being drawn (it can be deleted at once,
        with everything inside, and keeps no history) or already in use (it
        cannot be deleted, and every change is history). It goes back to
        being built only empty.
    '''
    BUILDING = 'BUILDING'
    IN_USE = 'IN_USE'


class WarehouseStatusIn(BaseModel):
    '''
        The status a warehouse is put in.
    '''
    status: WarehouseStatus


class LayoutEntity(str, Enum):
    '''
        What a change of the layout touched.
    '''
    WAREHOUSE = 'WAREHOUSE'


class LayoutAction(str, Enum):
    '''
        What a change of the layout did.
    '''
    CREATE = 'CREATE'
    UPDATE = 'UPDATE'
    RESHAPE = 'RESHAPE'
    DELETE = 'DELETE'


class Vertex(BaseModel):
    '''
        One vertex of an outline, in order.
    '''
    lat: float = Field(..., ge = -90, le = 90, description = 'Latitude.')
    lng: float = Field(..., ge = -180, le = 180, description = 'Longitude.')


class FacilityIn(BaseModel):
    '''
        A facility: its data, where it is and its ground.
    '''
    code: str = Field(..., min_length = 1, max_length = 40, description = 'Unique per client.')
    name: str = Field(..., min_length = 1, max_length = 120)
    city: str = Field(..., min_length = 1, max_length = 80,
                      description = 'Where the facility is.')
    address: str | None = Field(None, max_length = 200)
    phone: str | None = Field(None, max_length = 40)
    email: str | None = Field(None, max_length = 120)
    lat: float = Field(..., ge = -90, le = 90, description = 'Where the facility is.')
    lng: float = Field(..., ge = -180, le = 180)
    boundary: list[Vertex] = Field(..., min_length = 3, max_length = MAX_VERTICES,
                                   description = 'The ground, vertex by vertex, closed.')


class OutlineMeasures(BaseModel):
    '''
        What is measured from an outline, in metres; never stored.
    '''
    area_m2: float
    perimeter_m: float
    sides_m: list[float]
    width_m: float = Field(..., description = 'East to west across the outline.')
    length_m: float = Field(..., description = 'North to south across the outline.')


class FacilityOut(FacilityIn):
    '''
        A facility as stored, with its measures.
    '''
    facility_id: int
    measures: OutlineMeasures
    created_at: datetime


class FacilitiesResponse(BaseModel):
    '''
        The client's facilities.
    '''
    items: list[FacilityOut]


class WarehouseIn(BaseModel):
    '''
        A warehouse inside its facility's ground, outlined by its walls.
    '''
    code: str = Field(..., pattern = WAREHOUSE_CODE,
                      description = 'Its code in the facility, written by the client.')
    name: str = Field(..., min_length = 1, max_length = 120)
    height_m: float = Field(..., gt = 0, le = 100)
    boundary: list[Vertex] = Field(..., min_length = 3, max_length = MAX_VERTICES)
    note: str | None = Field(None, max_length = 200, description = 'Why the plan changed.')

    @field_validator('code', mode = 'before')
    @classmethod
    def _upper(
        cls,
        value: object
    ) -> object:
        '''
            The code as it is printed: in capitals, without surrounding spaces.

            Args:
                value (object): The code received.
        '''
        return as_upper(value)


class WarehouseOut(BaseModel):
    '''
        A warehouse as stored, with its code and its measures.
    '''
    warehouse_id: int
    facility_id: int
    code: str
    name: str
    height_m: float
    status: WarehouseStatus = WarehouseStatus.BUILDING
    boundary: list[Vertex]
    measures: OutlineMeasures
    vender_warehouse_id: int | None = None
    vender_id: int | None = Field(None, description = 'VENDER\'s id of the warehouse it is.')
    vender_code: str | None = Field(None, description = 'The code receipts and orders name.')
    vender_description: str | None = None
    sale: bool | None = Field(None, description = 'False: no order is served from it.')


class VenderMatchIn(BaseModel):
    '''
        Which of VENDER's warehouses a warehouse of the layout is, once VENDER
        sent them; none undoes the match.
    '''
    vender_warehouse_id: int | None = Field(None, ge = 1)


class WarehousesResponse(BaseModel):
    '''
        The active warehouses of a facility.
    '''
    items: list[WarehouseOut]


class LayoutChangeOut(BaseModel):
    '''
        One change of a saved version.
    '''
    entity: LayoutEntity
    entity_id: int
    action: LayoutAction
    old_code: str | None
    new_code: str | None


class VersionHeader(BaseModel):
    '''
        What every saved version of a plan says: its number, why, who, when.
    '''
    version_id: int
    number: int
    note: str | None
    created_by: str
    created_at: datetime


class LayoutVersionOut(VersionHeader):
    '''
        One saved version of a facility's plan: what changed one by one, and
        the warehouses as they were.
    '''
    changes: list[LayoutChangeOut]
    warehouses: list[WarehouseOut]


class LayoutVersionsResponse(BaseModel):
    '''
        The versions of a facility's plan, the latest first.
    '''
    items: list[LayoutVersionOut]


class TenantIn(BaseModel):
    '''
        A company of the partner's channel given its own portal and database:
        the company as AUTH names it and its subdomain, which also names its
        database (wms_<subdomain>).
    '''
    client: str = Field(..., min_length = 3, max_length = 120)
    subdomain: str = Field(..., min_length = 1, max_length = 40,
                           pattern = r'^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$')


class TenantOut(TenantIn):
    '''
        A company with its own portal and database.
    '''
    database_name: str
    created_by: str | None
    created_at: datetime


class TenantsResponse(BaseModel):
    '''
        The companies with their own portal and database.
    '''
    items: list[TenantOut]
