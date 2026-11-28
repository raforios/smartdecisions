/**
 * Doors and windows on a warehouse's walls, as the plan draws them, and the
 * aisles' priority by nearness to a loading door.
 *
 * Each one sits on a wall: wall n runs from vertex n of the outline to the
 * next (the last to the first), and the opening starts `offset_m` from
 * vertex n. The service checks the same rules; the page checks them first
 * so a door is never dropped where the save would be refused.
 */
import { containsPoint } from './geo.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const EPSILON = 1e-6;

/** The kinds, as the client reads them. */
export const OPENING_KINDS = {
    LOADING_DOOR: 'Puerta de carga',
    STAFF_DOOR: 'Puerta de personal',
    WINDOW: 'Ventana'
};

/** Sizes a new one starts with: the user corrects them to the real ones. */
export const OPENING_DEFAULTS = {
    LOADING_DOOR: { width_m: 4, height_m: 4.5, sill_m: null },
    STAFF_DOOR: { width_m: 1, height_m: 2.1, sill_m: null },
    WINDOW: { width_m: 2, height_m: 1.2, sill_m: 2.5 }
};

function node(tag, attributes = {}) {
    const element = document.createElementNS(SVG_NS, tag);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
    return element;
}

/** A wall's ends on the plan, its length, its direction and the side that faces inside. */
export function wallOf(outline, wall) {
    if (!outline || wall < 1 || wall > outline.length) return null;
    const start = outline[wall - 1];
    const end = outline[wall % outline.length];
    const length = Math.hypot(end.x - start.x, end.y - start.y);
    if (length <= EPSILON) return null;
    const along = { x: (end.x - start.x) / length, y: (end.y - start.y) / length };
    let inward = { x: -along.y, y: along.x };
    const middle = { x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 };
    if (!containsPoint(outline, { x: middle.x + inward.x * 0.2, y: middle.y + inward.y * 0.2 })) {
        inward = { x: -inward.x, y: -inward.y };
    }
    return { start, end, length, along, inward };
}

/** A point `distance` metres along a wall from its vertex n, moved `into` metres inside. */
const pointOn = (side, distance, into = 0) => ({
    x: side.start.x + side.along.x * distance + side.inward.x * into,
    y: side.start.y + side.along.y * distance + side.inward.y * into
});

/** Why an opening cannot stand where it is, or null: off its wall or on another of the same wall. */
export function openingProblem(opening, openings, outline) {
    const side = wallOf(outline, opening.wall);
    if (!side || opening.offset_m < -EPSILON || opening.offset_m + opening.width_m > side.length + EPSILON) {
        return 'OPENING_OFF_WALL';
    }
    const clash = openings.some((other) => other.id !== opening.id && other.wall === opening.wall &&
        other.offset_m < opening.offset_m + opening.width_m - EPSILON &&
        opening.offset_m < other.offset_m + other.width_m - EPSILON);
    return clash ? 'OPENINGS_OVERLAP' : null;
}

/** Where a new opening fits on a wall: its middle if free, else the first free stretch; null if none. */
export function freeOffset(opening, openings, outline) {
    const side = wallOf(outline, opening.wall);
    if (!side || opening.width_m > side.length + EPSILON) return null;
    const centred = (side.length - opening.width_m) / 2;
    const candidates = [centred, 0, ...openings.filter((one) => one.wall === opening.wall)
        .map((one) => one.offset_m + one.width_m)];
    const offset = candidates.find((one) => !openingProblem({ ...opening, offset_m: one }, openings, outline));
    return offset === undefined ? null : Math.round(offset * 100) / 100;
}

/** The middle of each loading door on the plan. */
export function doorPoints(openings, outline) {
    return openings.filter((one) => one.kind === 'LOADING_DOOR').map((one) => {
        const side = wallOf(outline, one.wall);
        return side ? pointOn(side, one.offset_m + one.width_m / 2) : null;
    }).filter(Boolean);
}

/**
 * Each aisle's priority, by its id: 1 for the one whose middle is nearest to
 * a loading door, then on; at the same distance, by number. Empty without
 * loading doors. The same rule as the service's.
 */
export function aislePriorities(aisles, openings, outline) {
    const doors = doorPoints(openings, outline);
    if (!doors.length) return new Map();
    const away = (aisle) => Math.round(Math.min(...doors.map((door) => Math.hypot(
        aisle.pos_x_m + aisle.width_m / 2 - door.x, aisle.pos_y_m + aisle.length_m / 2 - door.y))) * 1000);
    const ranked = [...aisles].sort((one, other) => away(one) - away(other) || one.number - other.number);
    return new Map(ranked.map((aisle, index) => [aisle.id, index + 1]));
}

/** A door: the gap in the wall, its leaf and the arc it swings; a loading door, a band inside. */
function doorShape(group, side, opening) {
    const hinge = pointOn(side, opening.offset_m);
    const latch = pointOn(side, opening.offset_m + opening.width_m);
    group.append(node('line', { class: 'plan-opening-gap', x1: hinge.x, y1: hinge.y, x2: latch.x, y2: latch.y }));
    if (opening.kind === 'LOADING_DOOR') {
        const deep = Math.min(1.2, opening.width_m / 3);
        const inner = [pointOn(side, opening.offset_m + opening.width_m, deep), pointOn(side, opening.offset_m, deep)];
        group.append(node('polygon', { class: 'plan-opening-band',
                                       points: [hinge, latch, ...inner].map((one) => `${one.x},${one.y}`).join(' ') }));
        return;
    }
    const open = pointOn(side, opening.offset_m, opening.width_m);
    group.append(node('line', { class: 'plan-opening-leaf', x1: hinge.x, y1: hinge.y, x2: open.x, y2: open.y }));
    const sweep = side.along.x * side.inward.y - side.along.y * side.inward.x > 0 ? 1 : 0;
    group.append(node('path', { class: 'plan-opening-arc',
                                d: `M ${latch.x} ${latch.y} A ${opening.width_m} ${opening.width_m} 0 0 ${sweep} ${open.x} ${open.y}` }));
}

/** A window: two thin lines along the wall, the glass between them. */
function windowShape(group, side, opening) {
    [-0.15, 0.15].forEach((into) => {
        const from = pointOn(side, opening.offset_m, into);
        const to = pointOn(side, opening.offset_m + opening.width_m, into);
        group.append(node('line', { class: 'plan-opening-glass', x1: from.x, y1: from.y, x2: to.x, y2: to.y }));
    });
}

/**
 * The doors and windows over the walls, each a group the page can select
 * and drag along its wall, and the number of each wall inside it.
 *
 * @param {object} plan
 * @param {object[]} plan.openings - With `id`, `kind`, `wall`, `offset_m`, `width_m`.
 * @param {{x: number, y: number}[]} plan.outline - The walls.
 * @param {string|null} plan.selectedId - The opening selected.
 * @param {boolean} plan.numbers - Whether to write each wall's number.
 */
export function openingsLayer({ openings, outline, selectedId, numbers }) {
    const layer = node('g', { class: 'plan-openings' });
    if (!outline) return layer;
    if (numbers) {
        outline.forEach((_, index) => {
            const side = wallOf(outline, index + 1);
            if (!side) return;
            // A quarter along the wall: a door added goes to its middle.
            const where = pointOn(side, side.length / 4, 1.2);
            const label = node('text', { class: 'plan-wall-number', x: where.x, y: where.y });
            label.textContent = index + 1;
            layer.append(label);
        });
    }
    openings.forEach((opening) => {
        const side = wallOf(outline, opening.wall);
        if (!side) return;
        const kind = opening.kind.toLowerCase().replace('_', '-');
        const group = node('g', { class: `plan-opening is-${kind}${opening.id === selectedId ? ' is-selected' : ''}`,
                                  'data-opening': opening.id, tabindex: 0 });
        (opening.kind === 'WINDOW' ? windowShape : doorShape)(group, side, opening);
        const title = node('title');
        title.textContent = `${opening.name || OPENING_KINDS[opening.kind]} · pared ${opening.wall}`;
        group.append(title);
        layer.append(group);
    });
    return layer;
}

/** Where a pointer falls along a wall, as the offset an opening of that width would start at. */
export function offsetAlong(outline, opening, point) {
    const side = wallOf(outline, opening.wall);
    if (!side) return opening.offset_m;
    const along = (point.x - side.start.x) * side.along.x + (point.y - side.start.y) * side.along.y;
    const offset = Math.min(Math.max(along - opening.width_m / 2, 0), side.length - opening.width_m);
    return Math.round(offset * 10) / 10;
}
