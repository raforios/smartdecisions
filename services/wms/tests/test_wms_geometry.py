'''
    The geometry the layout is checked with.

    What it protects: the measures of a known outline; an outline that
    crosses itself or has no floor is not a surface; a warehouse fits its
    ground leaning on its border or sharing a wall, never crossing out of it
    nor sharing floor with another.
'''
from schemas.wms import WmsError
from services import wms_geometry
from tests.layout_fixtures import A1, A2, A3, SITE, outline


def _latlng(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return [(vertex.lat, vertex.lng) for vertex in outline(points)]


def test_a_rectangle_measures_what_it_is():
    '''100 × 50 m: 5,000 m², 300 m around, its four sides.'''
    measures = wms_geometry.measure(_latlng([(0, 0), (100, 0), (100, 50), (0, 50)]))
    assert round(measures.area_m2) == 5000 and round(measures.perimeter_m) == 300
    assert [round(side) for side in measures.sides_m] == [100, 50, 100, 50]
    assert (round(measures.width_m), round(measures.length_m)) == (100, 50)


def test_an_outline_must_be_a_surface():
    '''Crossed sides, three points on a line, fewer than three points.'''
    assert wms_geometry.outline_problem(_latlng([(0, 0), (100, 50), (100, 0), (0, 50)])) \
        is WmsError.OUTLINE_CROSSES_ITSELF
    assert wms_geometry.outline_problem(_latlng([(0, 0), (50, 0), (100, 0)])) \
        is WmsError.OUTLINE_WITHOUT_SURFACE
    assert wms_geometry.outline_problem(_latlng([(0, 0), (50, 0)])) is WmsError.TOO_FEW_VERTICES
    assert wms_geometry.outline_problem(_latlng(SITE)) is None


def test_a_warehouse_fits_its_ground_without_sharing_floor():
    '''The sample fits; a shared wall and the border are fine; the rest is refused.'''
    site = _latlng(SITE)
    placed = [_latlng(A1), _latlng(A2)]
    assert wms_geometry.placement_problem(_latlng(A3), site, placed) is None
    assert wms_geometry.placement_problem(
        _latlng([(-1, -37), (7, -37), (7, -7), (-1, -7)]), site, placed) is None
    assert wms_geometry.placement_problem(
        _latlng([(-65, -45), (-55, -45), (-55, -40), (-65, -40)]), site, []) is None
    assert wms_geometry.placement_problem(
        _latlng([(-10, -30), (10, -30), (10, -10), (-10, -10)]), site, placed) \
        is WmsError.WAREHOUSES_OVERLAP
    assert wms_geometry.placement_problem(_latlng(A2), site, [_latlng(A2)]) \
        is WmsError.WAREHOUSES_OVERLAP
    assert wms_geometry.placement_problem(
        _latlng([(50, 20), (70, 20), (70, 40), (50, 40)]), site, []) \
        is WmsError.WAREHOUSE_OUTSIDE_SITE


def test_a_warehouse_cannot_fill_the_notch_of_its_ground():
    '''A U-shaped ground: the notch is outside, though every corner around it is inside.'''
    ground = _latlng([(-20, -20), (20, -20), (20, 20), (5, 20), (5, -5), (-5, -5),
                      (-5, 20), (-20, 20)])
    assert wms_geometry.placement_problem(
        _latlng([(0, 0), (10, 0), (10, 10), (0, 10)]), ground, []) \
        is WmsError.WAREHOUSE_OUTSIDE_SITE
