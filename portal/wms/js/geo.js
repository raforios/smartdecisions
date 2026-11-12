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
 * The points laid flat, in metres from the centre: x grows to the east and
 * y to the south, as a plan is read (north up).
 */
export function toPlane(points) {
    const centre = centreOf(points);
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
