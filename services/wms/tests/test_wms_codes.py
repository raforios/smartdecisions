'''
    The codes a product is read by, and reading a code.

    What they protect: a code read is a location (by its label or its
    code), a product with its presentation (VENDER's barcode as the unit's,
    or one of the client's codes), or nothing known (CODE_UNKNOWN); a code
    is given to one product of the client only, never one a product or a
    location already has; VENDER's barcode is listed but never removed
    here; another client's product or code is not found.
'''
import pytest

from core.exceptions import RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms_codes import CodeError, CodeIn, CodeKind, CodePresentation, ReadKind
from services import wms_codes, wms_inbound
from tests.layout_fixtures import CLIENT, MANAGER, OTHER_CLIENT, _database  # pylint: disable=unused-import
from tests.test_wms_initial_load import _label
from tests.test_wms_placement import _warehouse


def _product_id(
    db,
    sku: str
) -> int:
    return next(one.product_id for one in wms_inbound.list_products(db, CLIENT).items
                if one.sku == sku)


def test_a_code_read_is_a_location_a_product_or_nothing_known(db):
    '''A label and a location code; VENDER's barcode, the unit; a package code; nothing known.'''
    _warehouse(db)
    gall = _product_id(db, 'NUT-GALL-40')
    wms_codes.add_code(db, (CLIENT, gall), CodeIn(
        code = ' PALLET-GALL ', presentation = CodePresentation.PACKAGE,
        kind = CodeKind.CLIENT), MANAGER)

    by_label = wms_codes.read_code(db, CLIENT, _label(db, 'A1P1R1N2'))
    by_code = wms_codes.read_code(db, CLIENT, 'A1P1R1N2')
    assert (by_label.kind, by_label.location.code) == (ReadKind.LOCATION, 'A1P1R1N2')
    assert by_code.location == by_label.location
    unit = wms_codes.read_code(db, CLIENT, '7771234500012')
    assert (unit.kind, unit.product.sku, unit.product.presentation) == (
        ReadKind.PRODUCT, 'NUT-GALL-40', CodePresentation.UNIT)
    package = wms_codes.read_code(db, CLIENT, 'PALLET-GALL')
    assert (package.product.product_id, package.product.presentation) == (
        gall, CodePresentation.PACKAGE)
    unknown = wms_codes.read_code(db, CLIENT, 'ESCRITO-A-MANO')
    assert (unknown.kind, unknown.reason) == (ReadKind.UNKNOWN, CodeError.CODE_UNKNOWN)
    assert wms_codes.read_code(db, OTHER_CLIENT, 'PALLET-GALL').kind is ReadKind.UNKNOWN


def test_a_code_belongs_to_one_product_and_vender_s_barcode_stays(db):
    '''Taken by a code, a barcode or a location: refused; listed and removed; another client's.'''
    _warehouse(db)
    gall, salt = _product_id(db, 'NUT-GALL-40'), _product_id(db, 'SAL-MIN-25')
    added = wms_codes.add_code(db, (CLIENT, salt), CodeIn(
        code = 'SAL-25', presentation = CodePresentation.UNIT, kind = CodeKind.QR), MANAGER)
    assert [(one.code, one.from_vender) for one in added.items] == [('SAL-25', False)]
    for taken in ('SAL-25', '7771234500012', 'A1P1R1N1'):
        with pytest.raises(RegisterAlreadyExistsError) as refused:
            wms_codes.add_code(db, (CLIENT, gall), CodeIn(
                code = taken, presentation = CodePresentation.UNIT, kind = CodeKind.CLIENT),
                MANAGER)
        assert refused.value.detail == CodeError.CODE_TAKEN.value

    listed = wms_codes.list_codes(db, CLIENT, gall)
    assert [(one.code, one.from_vender, one.code_id) for one in listed.items] == [
        ('7771234500012', True, None)]
    left = wms_codes.remove_code(db, CLIENT, added.items[0].code_id, MANAGER)
    assert (left.sku, left.items) == ('SAL-MIN-25', [])
    with pytest.raises(RegisterNotFoundError) as gone:
        wms_codes.remove_code(db, CLIENT, added.items[0].code_id, MANAGER)
    assert gone.value.detail == CodeError.CODE_NOT_FOUND.value
    with pytest.raises(RegisterNotFoundError) as foreign:
        wms_codes.list_codes(db, OTHER_CLIENT, gall)
    assert foreign.value.detail == CodeError.PRODUCT_NOT_FOUND.value
