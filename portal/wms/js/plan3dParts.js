/**
 * How each kind of element is built in the 3D view, piece by piece: racks
 * with their uprights and beams, shelves with their boards, floor zones and
 * pallet spots, and the loads on each level as full as it is.
 *
 * Every builder receives `ctx`: Three.js, `put` (a piece at a place along the
 * element's long side and across its short one), the lists of pieces drawn
 * at once (`parts`) and the group the scene draws (`content`).
 */

// What a pallet and its load measure, in metres.
const PALLET = { width: 1.2, depth: 1.0, height: 0.14 };
// Longest span between two uprights of a rack, and between two posts of a shelf.
const RACK_BAY_M = 2.8;
const SHELF_BAY_M = 1.2;
// A carton on a shelf, along the shelf.
const CARTON_M = 0.45;
const LOAD_COLOR = '#c9a372';

/** Where each load stands along a span: `count` places evenly spread, centred. */
const spread = (span, count) => Array.from({ length: count }, (_, i) => -span / 2 + (span / count) * (i + 0.5));

/** How many of `places` hold something, for a share of volume in use (at least one when anything is held). */
const filledOf = (places, pct) => (pct > 0 ? Math.min(places, Math.max(1, Math.round((places * pct) / 100))) : 0);

/** Each level's floor height, from the floor up. */
const levelBases = (heights) => heights.reduce((bases, height, i) => [...bases, i ? bases[i - 1] + heights[i - 1] : 0], []);

/** Pallet racking: uprights, a pair of beams under each level above the floor, and its loads. */
export function rack(ctx, levels, span, depth, color) {
    const bays = Math.max(1, Math.ceil(span / RACK_BAY_M));
    const posts = Array.from({ length: bays + 1 }, (_, k) => -span / 2 + (span / bays) * k);
    const total = levels.reduce((sum, level) => sum + level.height, 0);
    const sides = [-depth / 2 + 0.05, depth / 2 - 0.05];
    const bases = levelBases(levels.map((level) => level.height));
    posts.forEach((a) => sides.forEach((b) => ctx.put(ctx.parts.uprights, a, 0, b, 0.08, total, 0.08)));
    // Ties across each frame, so a frame reads as one piece.
    posts.forEach((a) => {
        for (let y = 0.3; y < total; y += 1.2) ctx.put(ctx.parts.uprights, a, y, 0, 0.04, 0.04, depth - 0.1);
    });
    [...bases.slice(1), total - 0.12].forEach((y) => {
        for (let k = 0; k < bays; k++) {
            sides.forEach((b) => ctx.put(ctx.parts.beams, (posts[k] + posts[k + 1]) / 2, y - 0.12, b,
                span / bays - 0.08, 0.12, 0.05, color));
        }
    });
    levels.forEach((level, i) => {
        const places = Math.max(1, Math.round(span / (PALLET.width + 0.15)));
        const filled = filledOf(places, level.pct);
        spread(span, places).slice(0, filled).forEach((a, k) => {
            pallet(ctx, a, bases[i], 0, Math.min(PALLET.width, span / places - 0.1), Math.min(PALLET.depth, depth - 0.1),
                Math.min(level.height - 0.3, 1.5), k, level.label);
        });
    });
}

/** Shelving: posts, a board at each level and on top, and cartons on each board. */
export function shelf(ctx, levels, span, depth, color) {
    const bays = Math.max(1, Math.ceil(span / SHELF_BAY_M));
    const total = levels.reduce((sum, level) => sum + level.height, 0);
    const bases = levelBases(levels.map((level) => level.height));
    for (let k = 0; k <= bays; k++) {
        const a = -span / 2 + (span / bays) * k;
        [-depth / 2 + 0.03, depth / 2 - 0.03].forEach((b) => ctx.put(ctx.parts.uprights, a, 0, b, 0.05, total, 0.05));
    }
    [...bases.map((y) => y + 0.08), total - 0.03].forEach((y) => ctx.put(ctx.parts.boards, 0, y, 0, span, 0.03, depth, color));
    levels.forEach((level, i) => {
        const places = Math.max(1, Math.floor(span / CARTON_M));
        const filled = filledOf(places, level.pct);
        const size = Math.min(span / places - 0.05, CARTON_M - 0.05);
        spread(span, places).slice(0, filled).forEach((a, k) => {
            ctx.put(ctx.parts.loads, a, bases[i] + 0.11, 0, size, Math.max(0.1, (level.height - 0.15) * 0.7), depth * 0.8, cardboard(ctx, k), level.label);
        });
    });
}

/** A floor zone: its area marked in its kind's colour, with pallets on it as full as it is. */
export function floorZone(ctx, item, frame, levels, color) {
    const { THREE } = ctx;
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(item.width_m, item.length_m).rotateX(-Math.PI / 2),
        new THREE.MeshStandardMaterial({ color, transparent: true, opacity: 0.32, depthWrite: false }));
    plate.applyMatrix4(frame);
    plate.position.y = 0.012;
    const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
        [-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => new THREE.Vector3((a * item.width_m) / 2, 0.02, (b * item.length_m) / 2))),
        new THREE.LineBasicMaterial({ color }));
    edge.applyMatrix4(frame);
    ctx.content.add(plate, edge);
    const along = item.width_m >= item.length_m;
    const span = along ? item.width_m : item.length_m;
    const depth = along ? item.length_m : item.width_m;
    const rows = Math.max(1, Math.floor(depth / (PALLET.depth + 0.3)));
    const columns = Math.max(1, Math.floor(span / (PALLET.width + 0.3)));
    const filled = filledOf(rows * columns, levels[0].pct);
    const across = spread(depth, rows);
    spread(span, columns).forEach((a, column) => across.forEach((b, row) => {
        const k = column * rows + row;
        if (k < filled) pallet(ctx, a, 0, b, PALLET.width, PALLET.depth, Math.min(levels[0].height * 0.8, 1.5), k, levels[0].label);
    }));
}

/** Pallet spots on the floor: the pallets, loaded as full as the spot is. */
export function palletSpot(ctx, levels, span, depth, capacity) {
    const places = capacity > 0 ? capacity : Math.max(1, Math.round(span / (PALLET.width + 0.1)));
    const filled = filledOf(places, levels[0].pct);
    spread(span, places).forEach((a, k) => {
        const width = Math.min(PALLET.width, span / places - 0.05);
        if (k < filled) pallet(ctx, a, 0, 0, width, Math.min(PALLET.depth, depth), Math.min(levels[0].height * 0.85, 1.5), k, levels[0].label);
        else ctx.put(ctx.parts.pallets, a, 0, 0, width, PALLET.height, Math.min(PALLET.depth, depth));
    });
}

/** One pallet with its wrapped load on top. */
function pallet(ctx, a, y, b, width, depth, loadHeight, k, label) {
    ctx.put(ctx.parts.pallets, a, y, b, width, PALLET.height, depth);
    ctx.put(ctx.parts.loads, a, y + PALLET.height, b, width * 0.94, Math.max(0.2, loadHeight), depth * 0.95, cardboard(ctx, k), label);
}

/** The load's colour, a little different from its neighbour so the loads read apart. */
function cardboard(ctx, k) {
    const color = new ctx.THREE.Color(LOAD_COLOR);
    color.offsetHSL(0, 0, ((k * 37) % 7 - 3) * 0.012);
    return color;
}

// How a door or window shows on its wall: a pane a little thicker than the wall.
const OPENING_DEPTH_M = 0.3;
const OPENING_COLORS = { LOADING_DOOR: '#12796f', STAFF_DOOR: '#5b6b82', WINDOW: '#4a9bd9' };

/**
 * The doors and windows on the walls, each with its real width and height,
 * a window from its sill up. `ctx` holds Three.js, the group the scene draws
 * and the unit box standing on the floor.
 */
export function openingPanes(ctx, openings, outline) {
    openings.forEach((opening) => {
        const start = outline[opening.wall - 1];
        const end = outline[opening.wall % outline.length];
        if (!start || !end) return;
        const length = Math.hypot(end.x - start.x, end.y - start.y);
        if (!length) return;
        const share = (opening.offset_m + opening.width_m / 2) / length;
        const pane = new ctx.THREE.Mesh(ctx.box(), new ctx.THREE.MeshStandardMaterial({
            color: OPENING_COLORS[opening.kind], transparent: true,
            opacity: opening.kind === 'WINDOW' ? 0.45 : 0.75, roughness: 0.6 }));
        pane.scale.set(opening.width_m, opening.height_m, OPENING_DEPTH_M);
        pane.position.set(start.x + (end.x - start.x) * share, opening.sill_m || 0,
                          start.y + (end.y - start.y) * share);
        pane.rotation.y = -Math.atan2(end.y - start.y, end.x - start.x);
        ctx.content.add(pane);
    });
}
