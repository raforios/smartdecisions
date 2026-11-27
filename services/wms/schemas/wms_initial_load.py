'''
    WMS Schemas: the initial load of a warehouse that already works.

    VENDER sends what the warehouse holds as receipts marked as the initial
    load; they wait «to place». Whoever walks the warehouse registers what
    they find: the location by its label, the product, its lot and how many
    units or packages. What goes beyond what VENDER sent is a surplus; what
    is never found stays to place. The progress says both, per product and
    lot, for the client to show VENDER.
'''
from enum import Enum

from pydantic import BaseModel, Field


class LoadError(str, Enum):
    '''
        Why something found could not be registered.
    '''
    NOT_IN_INITIAL_LOAD = 'NOT_IN_INITIAL_LOAD'
    QUANTITY_REQUIRED = 'QUANTITY_REQUIRED'


class FoundIn(BaseModel):
    '''
        What the walk found in a location: the location by its label, the
        product by its SKU, its lot (none when it has none) and how many
        units and packages.
    '''
    label_id: str = Field(..., min_length = 1, max_length = 36)
    sku: str = Field(..., min_length = 1, max_length = 60)
    lot: str | None = Field(None, max_length = 60)
    units: float = Field(0, ge = 0)
    packages: float = Field(0, ge = 0)


class FoundOut(BaseModel):
    '''
        What was registered, in units, and where that product and lot stand
        now in the initial load.
    '''
    code: str = Field(..., description = 'The location.')
    sku: str
    lot: str | None
    quantity: float
    to_place: float = Field(..., description = 'What VENDER sent that is still not found.')
    surplus: float = Field(..., description = 'What was found beyond what VENDER sent.')


class LoadLineOut(BaseModel):
    '''
        A product and lot of the initial load, in units.
    '''
    sku: str
    name: str | None
    lot: str | None
    expected: float = Field(..., description = 'What VENDER sent.')
    found: float = Field(..., description = 'What the walk registered.')
    taken_out: float = Field(..., description = 'Taken out by orders before it was found.')
    to_place: float = Field(..., description = 'Sent by VENDER and neither found nor taken out.')
    surplus: float = Field(..., description = 'Found beyond what VENDER sent.')


class InitialLoadOut(BaseModel):
    '''
        The progress of a warehouse's initial load and its differences with
        VENDER: per product and lot, and in total.
    '''
    warehouse_id: int
    expected: float
    found: float
    taken_out: float
    to_place: float
    surplus: float
    lines: list[LoadLineOut]
