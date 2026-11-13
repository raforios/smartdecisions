/**
 * The ground under a facility: its outline as latitude and longitude points,
 * and what is measured from them — sides, perimeter, surface, and the plan
 * in metres the warehouses are drawn on.
 *
 * A site is a few hundred metres across, so the points are laid flat around
 * their centre (equirectangular projection) and measured there: the error is
 * far below a centimetre at that size. The surface is the shoelace formula on
 * those flat points; each side is also measured on the sphere (haversine).
 */

const EARTH_RADIUS_M = 6371008.8;
const RADIANS = Math.PI / 180;

/** Fewer points cannot close a surface. */
export const MIN_VERTICES = 3;

function centreOf(points) {
    const lat = points.reduce((sum, point) => sum + point.lat, 0) / points.length;
    const lng = points.reduce((sum, point) => sum + point.lng, 0) / points.length;
    return { lat, lng };
}

/**
 * The points laid flat, in metres from `centre` (their own centre when not
 * given): x grows to the east and y to the south, as a plan is read (north
 * up). Shapes compared with each other are laid flat around one centre.
 */
export function toPlane(points, centre = centreOf(points)) {
    const scaleX = EARTH_RADIUS_M * RADIANS * Math.cos(centre.lat * RADIANS);
    const scaleY = EARTH_RADIUS_M * RADIANS;
    return points.map((point) => ({
        x: (point.lng - centre.lng) * scaleX,
        y: (centre.lat - point.lat) * scaleY
    }));
}

/** The way back: metres around `centre` to latitude and longitude. */
export function fromPlane(centre, planePoints) {
    const scaleX = EARTH_RADIUS_M * RADIANS * Math.cos(centre.lat * RADIANS);
    const scaleY = EARTH_RADIUS_M * RADIANS;
    return planePoints.map((point) => ({
        lat: centre.lat - point.y / scaleY,
        lng: centre.lng + point.x / scaleX
    }));
}

/** Great-circle distance between two points, in metres. */
export function distance(from, to) {
    const deltaLat = (to.lat - from.lat) * RADIANS;
    const deltaLng = (to.lng - from.lng) * RADIANS;
    const chord = Math.sin(deltaLat / 2) ** 2 +
        Math.cos(from.lat * RADIANS) * Math.cos(to.lat * RADIANS) * Math.sin(deltaLng / 2) ** 2;
    return 2 * EARTH_RADIUS_M * Math.atan2(Math.sqrt(chord), Math.sqrt(1 - chord));
}

/** Each side of the closed outline: from vertex i to the next, the last back to the first. */
export function sides(points) {
    return points.map((point, index) => distance(point, points[(index + 1) % points.length]));
}

/** Surface of a flat polygon (shoelace), in square metres. */
export function planeArea(planePoints) {
    const twice = planePoints.reduce((sum, point, index) => {
        const next = planePoints[(index + 1) % planePoints.length];
        return sum + point.x * next.y - next.x * point.y;
    }, 0);
    return Math.abs(twice) / 2;
}

function orientation(a, b, c) {
    const turn = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
    if (Math.abs(turn) < 1e-9) return 0;
    return turn > 0 ? 1 : -1;
}

function onSegment(a, b, point) {
    return Math.min(a.x, b.x) - 1e-9 <= point.x && point.x <= Math.max(a.x, b.x) + 1e-9 &&
        Math.min(a.y, b.y) - 1e-9 <= point.y && point.y <= Math.max(a.y, b.y) + 1e-9;
}

/** Whether segment ab touches or crosses segment cd. */
export function segmentsMeet(a, b, c, d) {
    const [o1, o2, o3, o4] = [orientation(a, b, c), orientation(a, b, d),
                              orientation(c, d, a), orientation(c, d, b)];
    if (o1 !== o2 && o3 !== o4) return true;
    return (o1 === 0 && onSegment(a, b, c)) || (o2 === 0 && onSegment(a, b, d)) ||
        (o3 === 0 && onSegment(c, d, a)) || (o4 === 0 && onSegment(c, d, b));
}

/** Whether two sides that do not share a vertex meet: the outline crosses itself. */
export function crossesItself(planePoints) {
    const count = planePoints.length;
    for (let first = 0; first < count; first += 1) {
        for (let second = first + 1; second < count; second += 1) {
            const adjacent = second === first + 1 || (first === 0 && second === count - 1);
            if (!adjacent && segmentsMeet(planePoints[first], planePoints[(first + 1) % count],
                                          planePoints[second], planePoints[(second + 1) % count])) {
                return true;
            }
        }
    }
    return false;
}

/**
 * Everything measured from an outline, or the reason it is not a surface.
 *
 * @param {{lat: number, lng: number}[]} points - The vertices, in order.
 * @returns {{valid: boolean, reason: string|null, area_m2: number, perimeter_m: number,
 *            sides_m: number[], width_m: number, length_m: number}}
 */
export function measure(points) {
    const empty = { area_m2: 0, perimeter_m: 0, sides_m: [], width_m: 0, length_m: 0 };
    if (!points || points.length < MIN_VERTICES) return { valid: false, reason: 'TOO_FEW_VERTICES', ...empty };
    const plane = toPlane(points);
    const sidesM = sides(points);
    const xs = plane.map((point) => point.x);
    const ys = plane.map((point) => point.y);
    const result = {
        area_m2: planeArea(plane),
        perimeter_m: sidesM.reduce((sum, side) => sum + side, 0),
        sides_m: sidesM,
        width_m: Math.max(...xs) - Math.min(...xs),
        length_m: Math.max(...ys) - Math.min(...ys)
    };
    if (crossesItself(plane)) return { valid: false, reason: 'CROSSES_ITSELF', ...result };
    if (result.area_m2 < 1) return { valid: false, reason: 'NO_SURFACE', ...result };
    return { valid: true, reason: null, ...result };
}

/** Whether a flat point is inside a flat polygon; a point on its border counts as inside. */
export function containsPoint(polygon, point) {
    const onBorder = polygon.some((vertex, index) => {
        const next = polygon[(index + 1) % polygon.length];
        return orientation(vertex, next, point) === 0 && onSegment(vertex, next, point);
    });
    if (onBorder) return true;
    let inside = false;
    polygon.forEach((vertex, index) => {
        const previous = polygon[(index + polygon.length - 1) % polygon.length];
        if ((vertex.y > point.y) !== (previous.y > point.y) &&
            point.x < (previous.x - vertex.x) * (point.y - vertex.y) / (previous.y - vertex.y) + vertex.x) {
            inside = !inside;
        }
    });
    return inside;
}

/** Whether two sides cross each other properly: touching at an end or along a wall does not count. */
function sidesCross(a, b, c, d) {
    const [o1, o2, o3, o4] = [orientation(a, b, c), orientation(a, b, d),
                              orientation(c, d, a), orientation(c, d, b)];
    return o1 * o2 < 0 && o3 * o4 < 0;
}

function anySidesCross(first, second) {
    return first.some((a, i) => second.some((c, j) =>
        sidesCross(a, first[(i + 1) % first.length], c, second[(j + 1) % second.length])));
}

const middleOf = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/** Whether `inner` lies within `outer`: it may lean on its border, never cross it. */
export function liesWithin(inner, outer) {
    return inner.every((point) => containsPoint(outer, point)) &&
        inner.every((point, index) => containsPoint(outer, middleOf(point, inner[(index + 1) % inner.length]))) &&
        !anySidesCross(inner, outer);
}

/** Strictly inside: on the border does not count. */
function strictlyInside(polygon, point) {
    const onBorder = polygon.some((vertex, index) => {
        const next = polygon[(index + 1) % polygon.length];
        return orientation(vertex, next, point) === 0 && onSegment(vertex, next, point);
    });
    return !onBorder && containsPoint(polygon, point);
}

/**
 * Whether two flat polygons share surface. Two buildings may share a wall
 * (touching sides or vertices), never floor.
 */
export function overlap(first, second) {
    if (anySidesCross(first, second)) return true;
    const probes = (polygon) => [...polygon, ...polygon.map((point, index) =>
        middleOf(point, polygon[(index + 1) % polygon.length]))];
    const centroid = (polygon) => ({ x: polygon.reduce((sum, point) => sum + point.x, 0) / polygon.length,
                                    y: polygon.reduce((sum, point) => sum + point.y, 0) / polygon.length });
    return probes(first).some((point) => strictlyInside(second, point)) ||
        probes(second).some((point) => strictlyInside(first, point)) ||
        strictlyInside(second, centroid(first)) || strictlyInside(first, centroid(second));
}

/**
 * Whether a warehouse outline fits its site: a surface of its own, within
 * the ground, sharing no floor with the other warehouses.
 *
 * @returns {string|null} Why it does not fit, or null.
 */
export function placementProblem(outline, site, others) {
    const own = measure(outline);
    if (!own.valid) return own.reason;
    const centre = centreOf(site);
    const flat = toPlane(outline, centre);
    if (!liesWithin(flat, toPlane(site, centre))) return 'OUTSIDE_SITE';
    if (others.some((other) => overlap(flat, toPlane(other, centre)))) return 'OVERLAPS';
    return null;
}

/**
 * The corners of an aisle or element of a plan, turned around its centre by
 * `rotation_deg` (clockwise on the plan, where y grows downwards).
 */
export function corners(item) {
    const angle = ((item.rotation_deg || 0) * Math.PI) / 180;
    const cx = item.pos_x_m + item.width_m / 2;
    const cy = item.pos_y_m + item.length_m / 2;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => {
        const dx = (sx * item.width_m) / 2;
        const dy = (sy * item.length_m) / 2;
        return { x: cx + dx * cos - dy * sin, y: cy + dx * sin + dy * cos };
    });
}

/** Whether a point of a plan falls on an aisle or element, turned as it stands. */
export function covers(item, point) {
    return containsPoint(corners(item), point);
}
