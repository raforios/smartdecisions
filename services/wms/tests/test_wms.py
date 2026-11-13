'''
    The client's facilities.

    What they protect: a facility is saved with its ground and answers with
    its measures; another client's answers like a missing one; a code is
    used once per client; the ground changes only while every warehouse
    still fits.
'''
import pytest

from core.exceptions import InvalidInputError, RegisterAlreadyExistsError, RegisterNotFoundError
from schemas.wms import WmsError
from services import wms, wms_warehouses
from tests.layout_fixtures import (  # pylint: disable=unused-import
    A1,
    CLIENT,
    MANAGER,
    OTHER_CLIENT,
    _database,
    facility_in,
    warehouse_in
)


def test_a_facility_is_saved_with_its_ground_and_measures(db):
    '''The sample plot: five vertices, 11,125 m², listed for its client only.'''
    created = wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    assert len(created.boundary) == 5
    assert created.measures.area_m2 == pytest.approx(11125, abs = 1)
    assert [one.code for one in wms.list_facilities(db, CLIENT).items] == ['PLANTA-01']
    assert not wms.list_facilities(db, OTHER_CLIENT).items
    with pytest.raises(RegisterNotFoundError) as missing:
        wms.get_facility(db, OTHER_CLIENT, created.facility_id)
    assert missing.value.detail == WmsError.FACILITY_NOT_FOUND.value


def test_a_code_is_used_once_and_a_crossed_ground_is_refused(db):
    '''The same code again, or sides that cross: nothing is saved.'''
    wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    with pytest.raises(RegisterAlreadyExistsError) as taken:
        wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    assert taken.value.detail == WmsError.FACILITY_CODE_EXISTS.value
    with pytest.raises(InvalidInputError) as crossed:
        wms.create_facility(db, CLIENT, facility_in(
            'PLANTA-02', [(0, 0), (100, 50), (100, 0), (0, 50)]), MANAGER)
    assert crossed.value.detail == WmsError.OUTLINE_CROSSES_ITSELF.value
    assert wms.create_facility(db, OTHER_CLIENT, facility_in(), MANAGER).code == 'PLANTA-01'


def test_the_ground_changes_only_while_the_warehouses_fit(db):
    '''Shrunk off A1, refused; grown, accepted with its new measures.'''
    facility = wms.create_facility(db, CLIENT, facility_in(), MANAGER)
    wms_warehouses.create_warehouse(db, CLIENT, facility.facility_id, warehouse_in(A1), MANAGER)
    with pytest.raises(InvalidInputError) as left_out:
        wms.update_facility(db, CLIENT, facility.facility_id, facility_in(
            points = [(0, -45), (60, -45), (60, 45), (0, 45)]), MANAGER)
    assert left_out.value.detail == WmsError.WAREHOUSE_OUTSIDE_SITE.value
    grown = wms.update_facility(db, CLIENT, facility.facility_id, facility_in(
        points = [(-80, -60), (80, -60), (80, 60), (-80, 60)]), MANAGER)
    assert grown.measures.area_m2 == pytest.approx(160 * 120, abs = 1)
