'''
    The geometry of the layout: outlines given as latitude and longitude
    vertices, and what is measured and checked from them.

    A site is a few hundred metres across, so the vertices are laid flat
    around a centre (equirectangular projection) and measured there: the
    error is far below a centimetre at that size. The surface is the shoelace
    formula on the flat points; each side is measured on the sphere
    (haversine). The portal runs the same rules (`portal/wms/js/geo.js`) to
    answer while the user draws; this module is the one that decides.
'''
import math
from dataclasses import dataclass

from schemas.wms import WmsError

EARTH_RADIUS_M = 6371008.8
MIN_VERTICES = 3
# Below this, three points almost on a line: no floor to store anything on.
MIN_SURFACE_M2 = 1.0
_EPSILON = 1e-9

LatLng = tuple[float, float]
Point = tuple[float, float]


@dataclass(frozen = True)
class Measures:
    '''
        What is measured from a closed outline, in metres.
    '''
    area_m2: float
    perimeter_m: float
    sides_m: list[float]
    width_m: float
    length_m: float


def centre_of(vertices: list[LatLng]) -> LatLng:
    '''
        The mean of the vertices: the centre the outline is laid flat around.

        Args:
            vertices (list[tuple[float, float]]): The outline as (lat, lng).
    '''
    return (sum(lat for lat, _ in vertices) / len(vertices),
            sum(lng for _, lng in vertices) / len(vertices))


def to_plane(
    vertices: list[LatLng],
    centre: LatLng | None = None
) -> list[Point]:
    '''
        The vertices laid flat, in metres from `centre` (their own when not
        given): x grows to the east and y to the south, as a plan is read.
        Outlines compared with each other are laid flat around one centre.

        Args:
            vertices (list[tuple[float, float]]): The outline as (lat, lng).
            centre (LatLng | None): Where the plane is centred.
    '''
    lat0, lng0 = centre or centre_of(vertices)
    scale_x = EARTH_RADIUS_M * math.radians(1) * math.cos(math.radians(lat0))
    scale_y = EARTH_RADIUS_M * math.radians(1)
    return [((lng - lng0) * scale_x, (lat0 - lat) * scale_y) for lat, lng in vertices]


def distance(
    origin: LatLng,
    target: LatLng
) -> float:
    '''
        Great-circle distance between two vertices, in metres (haversine).

        Args:
            origin (LatLng): One vertex.
            target (LatLng): The other.
    '''
    delta_lat = math.radians(target[0] - origin[0])
    delta_lng = math.radians(target[1] - origin[1])
    chord = (math.sin(delta_lat / 2) ** 2 + math.cos(math.radians(origin[0]))
             * math.cos(math.radians(target[0])) * math.sin(delta_lng / 2) ** 2)
    return 2 * EARTH_RADIUS_M * math.atan2(math.sqrt(chord), math.sqrt(1 - chord))


def plane_area(points: list[Point]) -> float:
    '''
        Surface of a flat polygon (shoelace), in square metres.

        Args:
            points (list[Point]): The flat polygon.
    '''
    twice = sum(x * points[(index + 1) % len(points)][1] - points[(index + 1) % len(points)][0] * y
                for index, (x, y) in enumerate(points))
    return abs(twice) / 2


def _orientation(
    a: Point,
    b: Point,
    c: Point
) -> int:
    '''
        Which way c turns from the segment ab: 1, -1, or 0 when on its line.

        Args:
            a (Point): Start of the segment.
            b (Point): End of the segment.
            c (Point): The point looked at.
    '''
    turn = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if abs(turn) < _EPSILON:
        return 0
    return 1 if turn > 0 else -1


def _on_segment(
    a: Point,
    b: Point,
    point: Point
) -> bool:
    '''
        Whether a point on the line of ab lies between a and b.

        Args:
            a (Point): One end.
            b (Point): The other end.
            point (Point): A point on their line.
    '''
    return (min(a[0], b[0]) - _EPSILON <= point[0] <= max(a[0], b[0]) + _EPSILON
            and min(a[1], b[1]) - _EPSILON <= point[1] <= max(a[1], b[1]) + _EPSILON)


def _segments_meet(
    segment: tuple[Point, Point],
    other: tuple[Point, Point]
) -> bool:
    '''
        Whether two segments touch or cross.

        Args:
            segment (tuple[Point, Point]): One segment.
            other (tuple[Point, Point]): The other.
    '''
    (a, b), (c, d) = segment, other
    turns = (_orientation(a, b, c), _orientation(a, b, d),
             _orientation(c, d, a), _orientation(c, d, b))
    if turns[0] != turns[1] and turns[2] != turns[3]:
        return True
    return ((turns[0] == 0 and _on_segment(a, b, c)) or (turns[1] == 0 and _on_segment(a, b, d))
            or (turns[2] == 0 and _on_segment(c, d, a)) or (turns[3] == 0 and _on_segment(c, d, b)))


def _sides_cross(
    segment: tuple[Point, Point],
    other: tuple[Point, Point]
) -> bool:
    '''
        Whether two sides cross properly: touching at an end or along a wall does not count.

        Args:
            segment (tuple[Point, Point]): One side.
            other (tuple[Point, Point]): The other.
    '''
    (a, b), (c, d) = segment, other
    return (_orientation(a, b, c) * _orientation(a, b, d) < 0
            and _orientation(c, d, a) * _orientation(c, d, b) < 0)


def _sides(points: list[Point]) -> list[tuple[Point, Point]]:
    '''
        The sides of a polygon, the last one closing it.

        Args:
            points (list[Point]): The flat polygon.
    '''
    return [(point, points[(index + 1) % len(points)]) for index, point in enumerate(points)]


def crosses_itself(points: list[Point]) -> bool:
    '''
        Whether two sides that do not share a vertex meet.

        Args:
            points (list[Point]): The flat polygon.
    '''
    sides = _sides(points)
    count = len(sides)
    for first in range(count):
        for second in range(first + 1, count):
            adjacent = second == first + 1 or (first == 0 and second == count - 1)
            if not adjacent and _segments_meet(sides[first], sides[second]):
                return True
    return False


def _on_border(
    polygon: list[Point],
    point: Point
) -> bool:
    '''
        Whether a point lies on a side of the polygon.

        Args:
            polygon (list[Point]): The flat polygon.
            point (Point): The point.
    '''
    return any(_orientation(a, b, point) == 0 and _on_segment(a, b, point)
               for a, b in _sides(polygon))


def contains_point(
    polygon: list[Point],
    point: Point
) -> bool:
    '''
        Whether a flat point is inside a flat polygon; on its border counts.

        Args:
            polygon (list[Point]): The flat polygon.
            point (Point): The point.
    '''
    if _on_border(polygon, point):
        return True
    inside = False
    for index, (x, y) in enumerate(polygon):
        prev_x, prev_y = polygon[index - 1]
        if (y > point[1]) != (prev_y > point[1]) and \
                point[0] < (prev_x - x) * (point[1] - y) / (prev_y - y) + x:
            inside = not inside
    return inside


def _strictly_inside(
    polygon: list[Point],
    point: Point
) -> bool:
    '''
        Whether a point is inside the polygon and not on its border.

        Args:
            polygon (list[Point]): The flat polygon.
            point (Point): The point.
    '''
    return not _on_border(polygon, point) and contains_point(polygon, point)


def _middle(segment: tuple[Point, Point]) -> Point:
    '''
        The middle point of a segment.

        Args:
            segment (tuple[Point, Point]): The segment.
    '''
    (a, b) = segment
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _any_sides_cross(
    first: list[Point],
    second: list[Point]
) -> bool:
    '''
        Whether a side of one polygon crosses a side of the other.

        Args:
            first (list[Point]): One flat polygon.
            second (list[Point]): The other.
    '''
    return any(_sides_cross(side, other) for side in _sides(first) for other in _sides(second))


def lies_within(
    inner: list[Point],
    outer: list[Point]
) -> bool:
    '''
        Whether `inner` lies within `outer`: it may lean on its border,
        never cross it.

        Args:
            inner (list[Point]): The polygon that must fit.
            outer (list[Point]): The one that holds it.
    '''
    probes = inner + [_middle(side) for side in _sides(inner)]
    return (all(contains_point(outer, point) for point in probes)
            and not _any_sides_cross(inner, outer))


def _boxes_cross(
    first: list[Point],
    second: list[Point]
) -> bool:
    '''
        Whether the boxes that hold two flat polygons share more than a side.

        Args:
            first (list[Point]): One flat polygon.
            second (list[Point]): The other.
    '''
    return all(min(point[axis] for point in first) < max(point[axis] for point in second)
               and min(point[axis] for point in second) < max(point[axis] for point in first)
               for axis in (0, 1))


def overlap(
    first: list[Point],
    second: list[Point]
) -> bool:
    '''
        Whether two flat polygons share floor. Two buildings may share a
        wall (touching sides or vertices), never floor. Two whose boxes do
        not cross cannot share floor: that is told first, since a layout
        compares every pair of its elements.

        Args:
            first (list[Point]): One flat polygon.
            second (list[Point]): The other.
    '''
    if not _boxes_cross(first, second):
        return False
    if _any_sides_cross(first, second):
        return True

    def probes(polygon: list[Point]) -> list[Point]:
        centroid = (sum(x for x, _ in polygon) / len(polygon),
                    sum(y for _, y in polygon) / len(polygon))
        return polygon + [_middle(side) for side in _sides(polygon)] + [centroid]

    return (any(_strictly_inside(second, point) for point in probes(first))
            or any(_strictly_inside(first, point) for point in probes(second)))


def measure(vertices: list[LatLng]) -> Measures:
    '''
        Surface, perimeter, sides and the box that holds an outline.

        Args:
            vertices (list[tuple[float, float]]): The closed outline as (lat, lng).
    '''
    flat = to_plane(vertices)
    sides = [distance(vertex, vertices[(index + 1) % len(vertices)])
             for index, vertex in enumerate(vertices)]
    xs = [x for x, _ in flat]
    ys = [y for _, y in flat]
    return Measures(area_m2 = plane_area(flat), perimeter_m = sum(sides), sides_m = sides,
                    width_m = max(xs) - min(xs), length_m = max(ys) - min(ys))


def outline_problem(vertices: list[LatLng]) -> WmsError | None:
    '''
        Why an outline is not a surface of its own, or None.

        Args:
            vertices (list[tuple[float, float]]): The outline as (lat, lng).
    '''
    if len(vertices) < MIN_VERTICES:
        return WmsError.TOO_FEW_VERTICES
    flat = to_plane(vertices)
    if crosses_itself(flat):
        return WmsError.OUTLINE_CROSSES_ITSELF
    if plane_area(flat) < MIN_SURFACE_M2:
        return WmsError.OUTLINE_WITHOUT_SURFACE
    return None


def placement_problem(
    outline: list[LatLng],
    site: list[LatLng],
    others: list[list[LatLng]]
) -> WmsError | None:
    '''
        Whether a warehouse outline fits its site: a surface of its own,
        within the ground, sharing no floor with the other warehouses.

        Args:
            outline (list[tuple[float, float]]): The warehouse's walls.
            site (list[tuple[float, float]]): The facility's ground.
            others (list[list[tuple[float, float]]]): The walls of the other warehouses.
    '''
    problem = outline_problem(outline)
    if problem:
        return problem
    centre = centre_of(site)
    flat = to_plane(outline, centre)
    if not lies_within(flat, to_plane(site, centre)):
        return WmsError.WAREHOUSE_OUTSIDE_SITE
    if any(overlap(flat, to_plane(other, centre)) for other in others):
        return WmsError.WAREHOUSES_OVERLAP
    return None


@dataclass(frozen = True)
class PlanFrame:
    '''
        Where a warehouse's own plan starts and how it turns: its corner
        (the origin, as latitude and longitude) and the angle of its x axis
        from the east, in degrees. Fixed once, so reshaping the walls never
        moves what stands inside.
    '''
    origin: LatLng
    angle_deg: float


def _rotate(
    point: Point,
    angle_deg: float
) -> Point:
    '''
        A flat point turned around the origin.

        Args:
            point (Point): The point.
            angle_deg (float): The turn, counter-clockwise on the plan.
    '''
    angle = math.radians(angle_deg)
    return (point[0] * math.cos(angle) - point[1] * math.sin(angle),
            point[0] * math.sin(angle) + point[1] * math.cos(angle))


def plan_frame(vertices: list[LatLng]) -> PlanFrame:
    '''
        The plan of a warehouse: x along its longest wall, y across it, from
        the corner of the box that holds its walls.

        Args:
            vertices (list[tuple[float, float]]): The walls as (lat, lng).

        Returns:
            PlanFrame: Its origin and angle.
    '''
    centre = centre_of(vertices)
    flat = to_plane(vertices, centre)
    longest = max(_sides(flat), key = lambda side: math.dist(*side))
    (start, end) = longest
    angle = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])) % 180
    turned = [_rotate(point, -angle) for point in flat]
    corner = _rotate((min(x for x, _ in turned), min(y for _, y in turned)), angle)
    scale_x = EARTH_RADIUS_M * math.radians(1) * math.cos(math.radians(centre[0]))
    scale_y = EARTH_RADIUS_M * math.radians(1)
    origin = (centre[0] - corner[1] / scale_y, centre[1] + corner[0] / scale_x)
    return PlanFrame(origin = origin, angle_deg = angle)


def to_plan(
    vertices: list[LatLng],
    frame: PlanFrame
) -> list[Point]:
    '''
        Vertices on a warehouse's plan, in metres.

        Args:
            vertices (list[tuple[float, float]]): The points as (lat, lng).
            frame (PlanFrame): The warehouse's plan.

        Returns:
            list[Point]: The points on the plan.
    '''
    return [_rotate(point, -frame.angle_deg) for point in to_plane(vertices, frame.origin)]


def rectangle(
    corner: Point,
    size: Point,
    angle_deg: float = 0
) -> list[Point]:
    '''
        A rectangle of the plan as its four corners, turned around its centre.

        Args:
            corner (Point): Its top-left corner before turning.
            size (Point): Its width along x and length along y before turning.
            angle_deg (float): Its turn, clockwise on the plan (y grows downwards).
    '''
    (x, y), (width, length) = corner, size
    corners = [(x, y), (x + width, y), (x + width, y + length), (x, y + length)]
    if not angle_deg:
        return corners
    centre = (x + width / 2, y + length / 2)
    turned = [_rotate((px - centre[0], py - centre[1]), angle_deg) for px, py in corners]
    return [(centre[0] + px, centre[1] + py) for px, py in turned]
