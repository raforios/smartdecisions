/**
 * Location codes: what a rack, a pallet or a floor zone is called by where it
 * stands. `A1P3R5N2` reads warehouse 1, aisle 3, rack 5, level 2.
 *
 * Along an aisle the number follows the bays where the elements stand, the
 * way warehouses mark their racks: the aisle is divided into bays of a fixed
 * length counted from its start (its left end, or its top end when it runs
 * down the plan), odd numbers on one side and even on the other. A bay with
 * one element gives it its own number, so moving a rack changes its code
 * only. Several small pieces of a kind may share a bay (Rafael, 16-nov-2026:
 * no space is wasted): each takes the next number, and the bays after them
 * move up.
 */

/** Bay length when the aisle does not say, in metres: a standard rack. */
export const DEFAULT_BAY_M = 6;

/** How far from an aisle an element still belongs to it, in metres. */
const AISLE_REACH_M = 2.5;

/** Whether an aisle runs along its own width (true) or along its length (false), before turning. */
export function runsAcross(aisle) {
    return aisle.width_m >= aisle.length_m;
}

/**
 * An aisle's own axis: where it starts, which way it runs (turned as it
 * stands), how long and how wide it is. Modules are counted along it.
 */
function axisOf(aisle) {
    const across = runsAcross(aisle);
    const angle = (((aisle.rotation_deg || 0) + (across ? 0 : 90)) * Math.PI) / 180;
    const length = across ? aisle.width_m : aisle.length_m;
    const breadth = across ? aisle.length_m : aisle.width_m;
    const centre = { x: aisle.pos_x_m + aisle.width_m / 2, y: aisle.pos_y_m + aisle.length_m / 2 };
    const direction = { x: Math.cos(angle), y: Math.sin(angle) };
    return { centre, direction, length, breadth,
             start: { x: centre.x - (direction.x * length) / 2, y: centre.y - (direction.y * length) / 2 } };
}

/** A point on an aisle's axis: how far along it from its start, and to which side of it. */
function alongAisle(aisle, point) {
    const axis = axisOf(aisle);
    const along = (point.x - axis.start.x) * axis.direction.x + (point.y - axis.start.y) * axis.direction.y;
    const side = -(point.x - axis.centre.x) * axis.direction.y + (point.y - axis.centre.y) * axis.direction.x;
    return { along, side, axis };
}

const centreOf = (item) => ({ x: item.pos_x_m + item.width_m / 2, y: item.pos_y_m + item.length_m / 2 });

/** How far an element stands from an aisle: the gap between its near face and the aisle's strip. */
function gap(element, aisle) {
    const { along, side, axis } = alongAisle(aisle, centreOf(element));
    const beyondEnds = Math.max(-along, along - axis.length, 0);
    const beyondSides = Math.max(Math.abs(side) - axis.breadth / 2, 0);
    return Math.max(Math.hypot(beyondEnds, beyondSides) - Math.min(element.width_m, element.length_m) / 2, 0);
}

/** The aisle an element sits beside, or null when it is away from all of them. */
export function nearestAisle(element, aisles) {
    let best = null;
    let bestGap = AISLE_REACH_M;
    aisles.forEach((aisle) => {
        const distance = gap(element, aisle);
        if (distance <= bestGap) {
            best = aisle;
            bestGap = distance;
        }
    });
    return best;
}

/**
 * Numbers the elements beside one aisle, side by side and kind by kind (the
 * letter tells a rack from a floor zone in the same bay), in order from its
 * start: each takes its bay's number, or the next one when an earlier
 * element of that side and kind already took it. A side with gaps (a door,
 * a crossing aisle) simply skips numbers.
 */
function numberAlong(elements, aisle) {
    const bayLength = aisle.bay_m || DEFAULT_BAY_M;
    const rows = new Map();
    elements.forEach((element) => {
        const { along, side } = alongAisle(aisle, centreOf(element));
        // Odd numbers on the side the plans have always used: above an aisle that
        // runs across, left of one that runs down (codes already printed stay).
        const first = (runsAcross(aisle) ? side < 0 : side > 0) ? 1 : 2;
        const key = `${first}:${element.type}`;
        if (!rows.has(key)) rows.set(key, { first, row: [] });
        rows.get(key).row.push({ element, along, bay: Math.max(0, Math.floor(along / bayLength)) });
    });
    rows.forEach(({ first, row }) => {
        let slot = -1;
        row.sort((one, other) => one.along - other.along).forEach((one) => {
            slot = Math.max(one.bay, slot + 1);
            one.element.number = slot * 2 + first;
        });
    });
}

/**
 * Every element with the aisle it sits beside and its number there.
 *
 * Elements away from every aisle keep the number they had, so adding or
 * moving one does not renumber the rest; a new one (or one that comes from an
 * aisle and finds its number taken) gets the next free number of its type.
 */
export function assignAisles(elements, aisles) {
    const loose = [];
    const placed = elements.map((element) => {
        const aisle = nearestAisle(element, aisles);
        const next = { ...element, aisle_id: aisle ? aisle.id : null };
        if (!aisle) loose.push({ item: next, keeps: !element.aisle_id && element.number > 0 });
        return next;
    });
    aisles.forEach((aisle) => numberAlong(placed.filter((one) => one.aisle_id === aisle.id), aisle));
    const used = new Map();
    const take = (type, number) => {
        if (!used.has(type)) used.set(type, new Set());
        used.get(type).add(number);
    };
    // Those that already had a number here keep it, first come first served.
    loose.filter((one) => one.keeps).forEach((one) => {
        const taken = used.get(one.item.type);
        if (taken && taken.has(one.item.number)) one.keeps = false;
        else take(one.item.type, one.item.number);
    });
    loose.filter((one) => !one.keeps)
        .sort((one, other) => one.item.pos_y_m - other.item.pos_y_m || one.item.pos_x_m - other.item.pos_x_m)
        .forEach((one) => {
            const taken = used.get(one.item.type) || new Set();
            one.item.number = Math.max(0, ...taken) + 1;
            take(one.item.type, one.item.number);
        });
    return placed;
}

/**
 * The parts that are there, with the client's separator between them
 * (Rafael, 14-nov-2026: each client codes its locations).
 */
const joined = (coding, ...parts) => parts.filter(Boolean).join(coding.separator);

/** `P3`: an aisle's own part of the code, with the client's prefix. */
export const aislePart = (coding, aisle) => `${coding.aisle_prefix}${aisle.number}`;

/** `A1P3R5`: the element's own code, without its level. */
export function elementCode(warehouse, aisles, types, element, coding) {
    const aisle = aisles.find((one) => one.id === element.aisle_id);
    const type = types.find((one) => one.code === element.type);
    return joined(coding, warehouse.code, aisle ? aislePart(coding, aisle) : '',
                  `${type ? type.code_letter : '?'}${element.number}`);
}

/** `N2`: a level's part of the code, with the client's prefix. */
export const levelPart = (coding, level) => `${coding.level_prefix}${level}`;

/** Every location of an element: one per level, or the element itself. */
export function locationCodes(warehouse, aisles, types, element, coding) {
    const code = elementCode(warehouse, aisles, types, element, coding);
    const type = types.find((one) => one.code === element.type);
    if (!type || !type.has_levels) return [code];
    return Array.from({ length: element.level_heights.length },
                      (_, index) => joined(coding, code, levelPart(coding, index + 1)));
}

/** An element's code without its warehouse, as the plan labels it: `P3R5`. */
export function planLabel(warehouse, coding, code) {
    const prefix = `${warehouse.code}${coding.separator}`;
    return code.startsWith(prefix) ? code.slice(prefix.length) : code;
}
