'''
    WMS Schemas: the replacement of a receipt VENDER resent with other
    quantities. It is never applied by itself: it waits until the person in
    charge or an operator of the facility confirms that the quantities are
    indeed different, and then it replaces the receipt; refused, it stays as
    an inconsistency. VENDER reads where it stands in the receipt's status.
'''
from enum import Enum

from pydantic import BaseModel, Field

from schemas.wms_inbound import ReplacementStatus, ReplacementView


class ReplacementError(str, Enum):
    '''
        Why a decision on a replacement was refused.
    '''
    REPLACEMENT_NOT_FOUND = 'REPLACEMENT_NOT_FOUND'
    ALREADY_DECIDED = 'ALREADY_DECIDED'


class ReplacementOut(ReplacementView):
    '''
        A replacement as the warehouse sees it, to decide on it.
    '''
    replacement_id: int
    request_id: int
    vender_id: str | None
    vender_warehouse_code: str
    supplier_name: str
    sent_by: str | None
    decided_by: str | None


class ReplacementsResponse(BaseModel):
    '''
        The replacements asked for, the oldest first.
    '''
    items: list[ReplacementOut]


class ReplacementQuery(BaseModel):
    '''
        Which replacements to list: by where they stand, the pending ones
        when not given, and of one warehouse when given.
    '''
    status: ReplacementStatus = ReplacementStatus.PENDING
    warehouse_id: int | None = Field(None, ge = 1)
