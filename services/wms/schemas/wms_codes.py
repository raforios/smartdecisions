'''
    WMS Schemas: the codes a product is read by, and reading a code.

    A product may carry several codes: per presentation (the unit or the
    package) and per kind (a barcode, a QR, or the client's own code, even
    written by hand on a product that brings none). The barcode VENDER sends
    in the catalog is read as the unit's. A code is the client's: two of its
    products never share one, nor does a product share it with a location.
    Reading a code says whether it is a location, a product (with its
    presentation) or nothing known (CODE_UNKNOWN), which the walk then
    associates to a product of the catalog.
'''
from enum import Enum
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field


def _trimmed(value: object) -> object:
    '''
        A code as read, without the spaces a scanner or a hand may add.

        Args:
            value (object): What arrived.
    '''
    return value.strip() if isinstance(value, str) else value


ReadCode = Annotated[str, BeforeValidator(_trimmed), Field(min_length = 1, max_length = 60)]


class CodePresentation(str, Enum):
    '''
        What a code stands for: one unit of the product or one package.
    '''
    UNIT = 'UNIT'
    PACKAGE = 'PACKAGE'


class CodeKind(str, Enum):
    '''
        How a code is written: a barcode, a QR, or the client's own code.
    '''
    BARCODE = 'BARCODE'
    QR = 'QR'
    CLIENT = 'CLIENT'


class CodeError(str, Enum):
    '''
        Why a code was refused or not found.
    '''
    CODE_TAKEN = 'CODE_TAKEN'
    CODE_UNKNOWN = 'CODE_UNKNOWN'
    CODE_NOT_FOUND = 'CODE_NOT_FOUND'
    PRODUCT_NOT_FOUND = 'PRODUCT_NOT_FOUND'


class CodeIn(BaseModel):
    '''
        A code given to a product.
    '''
    code: ReadCode
    presentation: CodePresentation
    kind: CodeKind


class CodeOut(BaseModel):
    '''
        A code of a product; VENDER's barcode comes from the catalog and is
        changed only there (`code_id` none).
    '''
    code_id: int | None
    code: str
    presentation: CodePresentation
    kind: CodeKind
    from_vender: bool


class CodesResponse(BaseModel):
    '''
        A product's codes: VENDER's barcode first, then the client's.
    '''
    product_id: int
    sku: str
    items: list[CodeOut]


class ReadKind(str, Enum):
    '''
        What a code read turned out to be.
    '''
    LOCATION = 'LOCATION'
    PRODUCT = 'PRODUCT'
    UNKNOWN = 'UNKNOWN'


class ReadLocation(BaseModel):
    '''
        The location a code names.
    '''
    warehouse_id: int
    label_id: str
    code: str


class ReadProduct(BaseModel):
    '''
        The product a code names, and in which presentation.
    '''
    product_id: int
    sku: str
    name: str | None
    factor: int
    presentation: CodePresentation


class ReadOut(BaseModel):
    '''
        A code read: a location, a product, or nothing known.
    '''
    code: str
    kind: ReadKind
    location: ReadLocation | None = None
    product: ReadProduct | None = None
    reason: CodeError | None = Field(None, description = 'CODE_UNKNOWN when it is nothing known.')
