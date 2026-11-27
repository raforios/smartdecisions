/**
 * The plan: an SVG drawn in metres, with rectangles that are dragged into
 * place. The same drawing serves the facility (its warehouses) and each
 * warehouse (its aisles and elements), and, read-only, a version from the
 * history.
 *
 * Rules the plan keeps while dragging: a rectangle snaps to half a metre,
 * stays inside the plan (and inside the walls, when the plan has them), and
 * never lands on another one — while it overlaps or leaves the walls it turns
 * red, and if it is dropped there it goes back to where it was. Doors and
 * windows slide only along their own wall.
 */

import { corners, covers, overlap } from './geo.js';
import { offsetAlong, openingsLayer } from './planOpenings.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
const SNAP_M = 0.5;
// A turn snaps to one degree, or to fifteen with Shift held.
const SNAP_DEG = 1;
const SNAP_DEG_SHIFT = 15;
// What a drawn aisle needs at least, along and across, in metres.
const MIN_DRAWN_M = 0.5;
// An element is drawn in a light tone of its kind's colour; how full it is,
// in the colour itself. The share of white in the tone.
const LIGHT_SHARE = 0.6;
// The fill stays inside the outline, so the outline still shows.
const FILL_INSET_M = 0.06;

/** A colour `#rrggbb` mixed with white: `share` 0 leaves it, 1 makes it white. */
function lighter(hex, share) {
    const channels = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16));
    return `rgb(${channels.map((value) => Math.round(value + (255 - value) * share)).join(', ')})`;
}

/**
 * How full an element is: each of its locations (levels) by volume, as the
 * service measures it, and their average, which the plan paints.
 *
 * @param {object} element - With its `locations`.
 * @param {Map} byLabel - What each location holds, by label id.
 * @returns {{average: number, levels: {code: string, pct: number}[]}}
 */
export function occupancyOf(element, byLabel) {
    const levels = element.locations.map((spot) => ({
        code: spot.code, pct: (byLabel.get(spot.label_id) || { used_volume_pct: 0 }).used_volume_pct }));
    const average = levels.length ? levels.reduce((sum, one) => sum + one.pct, 0) / levels.length : 0;
    return { average, levels };
}

/** The tooltip of a stocked element: each level and the average. */
export function occupancyTitle(element, byLabel) {
    const { average, levels } = occupancyOf(element, byLabel);
    const pct = (value) => `${Math.round(value)} %`;
    return [...levels.map((one) => `${one.code}: ${pct(one.pct)}`),
            ...(levels.length > 1 ? [`Promedio: ${pct(average)}`] : [])].join('\n');
}

/** Whether two rectangles share any area, turned as they stand (touching edges do not). */
export function overlaps(one, other) {
    return overlap(corners(one), corners(other));
}

const centreOf = (item) => ({ x: item.pos_x_m + item.width_m / 2, y: item.pos_y_m + item.length_m / 2 });
const round = (value, step) => Math.round(value / step) * step;

/**
 * The first free spot for a new rectangle, scanning from the plan's top-left
 * corner; `inside` (when given) says whether a spot is within the walls.
 */
export function freeSpot(item, others, width, length, inside = () => true) {
    for (let y = 1; y + item.length_m <= length; y += 1) {
        for (let x = 1; x + item.width_m <= width; x += 1) {
            const probe = { ...item, pos_x_m: x, pos_y_m: y };
            if (inside(probe) && !others.some((other) => overlaps(probe, other))) return { x, y };
        }
    }
    return null;
}

const snap = (value) => Math.round(value / SNAP_M) * SNAP_M;
const node = (name, attributes = {}) => {
    const element = document.createElementNS(SVG_NS, name);
    Object.entries(attributes).forEach(([key, value]) => element.setAttribute(key, value));
    return element;
};

export class PlanEditor {
    /**
     * @param {object} options
     * @param {HTMLElement} options.host - Where the SVG goes.
     * @param {number} options.width - The plan's width, in metres.
     * @param {number} options.length - The plan's length, in metres.
     * @param {Function} options.look - item → {fill, stroke, label, sub, kind, used, glow}; an
     *     element's `#rrggbb` fill is drawn light, `used` (0 to 100) fills it in that colour,
     *     and `glow` makes it pulse: what the page wants seen at once.
     * @param {boolean} [options.readOnly]
     * @param {Function} [options.onSelect] - item | null.
     * @param {Function} [options.onDrop] - (item, x, y) after a valid drop.
     * @param {Function} [options.onOpen] - item, on double click.
     * @param {Function} [options.onBlocked] - item, when a drop lands on another one.
     * @param {string} [options.defs] - SVG patterns the looks may name as fills.
     * @param {{x: number, y: number}[]} [options.outline] - The walls, when the plan is not a rectangle.
     * @param {Function} [options.fits] - item → whether it stands within the walls.
     * @param {boolean} [options.locked] - Items are selected but never moved (placing stock).
     * @param {Function} [options.rotatable] - item → whether it shows the handle that turns it.
     * @param {Function} [options.onRotate] - (item, angle) after a valid turn.
     * @param {{x: number, y: number}[]} [options.route] - A walk drawn over the plan, its
     *     stops numbered in order.
     * @param {object[]} [options.openings] - Doors and windows on the walls (`planOpenings.js`).
     * @param {boolean} [options.wallNumbers] - Whether to write each wall's number.
     * @param {Function} [options.onOpeningSelect] - opening, when one is selected.
     * @param {Function} [options.onOpeningDrop] - (opening, offset_m) after one is dragged along its wall.
     */
    constructor(options) {
        Object.assign(this, { items: [], openings: [], selectedId: null, drag: null }, options);
        this.svg = node('svg', { class: 'plan-svg', viewBox: `0 0 ${this.width} ${this.length}`,
                                 role: 'img', 'aria-label': 'Plano' });
        this.host.replaceChildren(this.svg);
        if (!this.readOnly) {
            this.svg.addEventListener('pointermove', (event) => this.move(event));
            this.svg.addEventListener('pointerup', (event) => this.release(event));
            this.svg.addEventListener('pointerdown', (event) => {
                if (this.drawing) {
                    this.drawStep(event);
                    return;
                }
                if (event.target === this.svg || event.target.classList.contains('plan-floor')) this.select(null);
            });
            window.addEventListener('keydown', (event) => {
                if (event.key === 'Escape' && this.drawing) this.stopDrawing();
            });
        }
    }

    setItems(items) {
        this.items = items;
        this.render();
        if (this.follower) this.follower.setItems(items);
    }

    /** The doors and windows to draw on the walls. */
    setOpenings(openings) {
        this.openings = openings;
        this.render();
    }

    /**
     * Another view of the same plan (the 3D one): it hears every new set of
     * items, every selection and every redraw, and shows them its own way.
     */
    follow(view) {
        this.follower = view;
    }

    select(id) {
        this.selectedId = id;
        this.render();
        if (this.follower) this.follower.select(id);
        const opening = this.openings.find((one) => one.id === id);
        if (opening && this.onOpeningSelect) {
            this.onOpeningSelect(opening);
            return;
        }
        if (this.onSelect) this.onSelect(this.items.find((item) => item.id === id) || null);
    }

    /** Starts dragging a door or window along its wall. */
    grabOpening(event, opening) {
        // Where stock is placed or read, doors and windows only show.
        if (this.readOnly || this.locked) return;
        event.stopPropagation();
        this.drag = { id: opening.id, opening: true, from: opening.offset_m, moved: false };
        this.svg.setPointerCapture(event.pointerId);
        if (this.selectedId !== opening.id) this.select(opening.id);
    }

    /** Pointer position in plan metres. */
    point(event) {
        const at = this.svg.createSVGPoint();
        at.x = event.clientX;
        at.y = event.clientY;
        return at.matrixTransform(this.svg.getScreenCTM().inverse());
    }

    grab(event, item) {
        if (this.readOnly) return;
        event.stopPropagation();
        if (this.locked) {
            this.select(item.id);
            return;
        }
        const at = this.point(event);
        this.drag = { id: item.id, dx: at.x - item.pos_x_m, dy: at.y - item.pos_y_m,
                      from: { x: item.pos_x_m, y: item.pos_y_m }, moved: false };
        this.svg.setPointerCapture(event.pointerId);
        if (this.selectedId !== item.id) this.select(item.id);
    }

    /** Starts turning the selected item with its handle. */
    grabHandle(event, item) {
        event.stopPropagation();
        this.drag = { id: item.id, rotating: true, from: item.rotation_deg || 0, moved: false };
        this.svg.setPointerCapture(event.pointerId);
    }

    move(event) {
        if (this.drawing) {
            this.drawMove(event);
            return;
        }
        if (!this.drag) return;
        const at = this.point(event);
        if (this.drag.opening) {
            const opening = this.openings.find((one) => one.id === this.drag.id);
            const offset = offsetAlong(this.outline, opening, at);
            if (offset === opening.offset_m) return;
            opening.offset_m = offset;
            this.drag.moved = true;
            this.render();
            return;
        }
        const item = this.items.find((one) => one.id === this.drag.id);
        if (this.drag.rotating) {
            const centre = centreOf(item);
            const step = event.shiftKey ? SNAP_DEG_SHIFT : SNAP_DEG;
            let angle = round((Math.atan2(at.y - centre.y, at.x - centre.x) * 180) / Math.PI + 90, step);
            if (angle > 180) angle -= 360;
            if (angle === (item.rotation_deg || 0)) return;
            item.rotation_deg = angle;
            this.drag.moved = true;
            this.drag.blocked = this.clashes(item);
            this.render();
            return;
        }
        // The centre stays on the plan; whether it fits is the walls' to say.
        const x = Math.min(Math.max(snap(at.x - this.drag.dx), -item.width_m / 2), this.width - item.width_m / 2);
        const y = Math.min(Math.max(snap(at.y - this.drag.dy), -item.length_m / 2), this.length - item.length_m / 2);
        if (x === item.pos_x_m && y === item.pos_y_m) return;
        item.pos_x_m = x;
        item.pos_y_m = y;
        this.drag.moved = true;
        this.drag.blocked = this.clashes(item);
        this.render();
    }

    release(event) {
        if (this.drawing) {
            this.drawRelease(event);
            return;
        }
        if (!this.drag) return;
        const { id, from, moved, blocked, rotating, opening } = this.drag;
        this.drag = null;
        if (this.svg.hasPointerCapture(event.pointerId)) this.svg.releasePointerCapture(event.pointerId);
        if (opening) {
            const dragged = this.openings.find((one) => one.id === id);
            const offset = dragged.offset_m;
            // Like a drop: offered to the page from where it started.
            dragged.offset_m = from;
            this.render();
            if (moved && this.onOpeningDrop) this.onOpeningDrop(dragged, offset);
            return;
        }
        const item = this.items.find((one) => one.id === id);
        if (!moved) return;
        if (rotating) {
            const angle = item.rotation_deg;
            item.rotation_deg = from;
            this.render();
            if (blocked) {
                if (this.onBlocked) this.onBlocked(item);
                return;
            }
            if (this.onRotate) this.onRotate(item, angle);
            return;
        }
        const { pos_x_m: x, pos_y_m: y } = item;
        // The drop is offered to the page from where it started: the page
        // decides (and may ask the user) before anything changes.
        item.pos_x_m = from.x;
        item.pos_y_m = from.y;
        this.render();
        if (blocked) {
            if (this.onBlocked) this.onBlocked(item);
            return;
        }
        if (this.onDrop) this.onDrop(item, x, y);
    }

    /** The item under a point of the plan (aisles last), or null. */
    itemAt(x, y) {
        const under = this.items.filter((item) => covers(item, { x, y }));
        return under.find((item) => this.look(item).kind !== 'aisle') || under[0] || null;
    }

    /** Whether a rectangle lands on another one or out of the walls. */
    clashes(item) {
        return (this.fits && !this.fits(item)) ||
            this.items.some((other) => other.id !== item.id && overlaps(item, other));
    }

    render() {
        const { width, length } = this;
        // Redrawing replaces the shapes: keyboard focus goes back to the selected one.
        const hadFocus = this.svg.contains(document.activeElement);
        const minor = width > 80 ? 5 : 1;
        this.svg.replaceChildren(node('rect', { class: `plan-floor${this.outline ? ' is-outside' : ''}`,
                                                x: 0, y: 0, width, height: length }));
        if (this.outline) {
            this.svg.append(node('polygon', { class: 'plan-floor plan-walls',
                                              points: this.outline.map((point) => `${point.x},${point.y}`).join(' ') }));
        }
        if (this.defs) {
            const defs = node('defs');
            defs.innerHTML = this.defs;
            this.svg.prepend(defs);
        }
        const grid = node('g', { class: 'plan-grid' });
        for (let x = minor; x < width; x += minor) {
            grid.append(node('line', { x1: x, y1: 0, x2: x, y2: length, class: x % (minor * 5) ? '' : 'is-major' }));
        }
        for (let y = minor; y < length; y += minor) {
            grid.append(node('line', { x1: 0, y1: y, x2: width, y2: y, class: y % (minor * 5) ? '' : 'is-major' }));
        }
        this.svg.append(grid, this.ruler());
        if (this.openings.length || this.wallNumbers) {
            const layer = openingsLayer({ openings: this.openings, outline: this.outline,
                                          selectedId: this.selectedId, numbers: this.wallNumbers });
            layer.querySelectorAll('[data-opening]').forEach((group) => {
                const opening = this.openings.find((one) => one.id === group.dataset.opening);
                group.addEventListener('pointerdown', (event) => this.grabOpening(event, opening));
            });
            this.svg.append(layer);
        }
        // Aisles under everything else, so a rack beside one is never hidden.
        const ordered = [...this.items].sort((one, other) =>
            (this.look(one).kind === 'aisle' ? 0 : 1) - (this.look(other).kind === 'aisle' ? 0 : 1));
        ordered.forEach((item) => this.svg.append(this.shape(item)));
        if (this.route?.length) this.svg.append(this.walk());
        if (this.drawing && this.drawing.phase !== 'start') this.svg.append(this.drawingShape());
        if (hadFocus && this.selectedId) {
            const selected = this.svg.querySelector(`[data-id="${this.selectedId}"]`);
            if (selected) selected.focus();
        }
        if (this.follower) this.follower.refresh();
    }

    /** The route: a line from stop to stop, each stop a numbered dot. */
    walk() {
        const group = node('g', { class: 'plan-route' });
        group.append(node('polyline', { points: this.route.map((stop) => `${stop.x},${stop.y}`).join(' ') }));
        this.route.forEach((stop, index) => {
            group.append(node('circle', { cx: stop.x, cy: stop.y, r: 0.7 }));
            const number = node('text', { x: stop.x, y: stop.y, 'font-size': 0.8 });
            number.textContent = String(index + 1);
            group.append(number);
        });
        return group;
    }

    /** A scale bar in the corner: what ten metres look like on this plan. */
    ruler() {
        const step = this.width > 80 ? 10 : 5;
        const y = this.length - 1.2;
        const group = node('g', { class: 'plan-ruler' });
        group.append(node('line', { x1: 1, y1: y, x2: 1 + step, y2: y }));
        const label = node('text', { x: 1 + step / 2, y: y - 0.5 });
        label.textContent = `${step} m`;
        group.append(label);
        return group;
    }

    shape(item) {
        const look = this.look(item);
        const blocked = this.drag && this.drag.id === item.id && this.drag.blocked;
        const classes = ['plan-item', `is-${look.kind}`];
        if (item.id === this.selectedId) classes.push('is-selected');
        if (blocked) classes.push('is-blocked');
        if (look.glow) classes.push('is-glowing');
        const centre = centreOf(item);
        const group = node('g', { class: classes.join(' '), tabindex: this.readOnly ? -1 : 0,
                                  'data-id': item.id,
                                  transform: `rotate(${item.rotation_deg || 0} ${centre.x} ${centre.y})` });
        const tinted = look.kind === 'element' && /^#[0-9a-f]{6}$/i.test(look.fill || '');
        group.append(node('rect', { x: item.pos_x_m, y: item.pos_y_m, width: item.width_m, height: item.length_m,
                                    rx: look.kind === 'warehouse' ? 0.6 : 0.15,
                                    fill: tinted ? lighter(look.fill, LIGHT_SHARE) : look.fill, stroke: look.stroke }));
        if (tinted && look.used > 0) group.append(this.fill(item, look));
        const size = Math.max(0.5, Math.min(item.width_m, item.length_m) * (look.kind === 'warehouse' ? 0.12 : 0.55));
        const text = node('text', { x: item.pos_x_m + item.width_m / 2, y: item.pos_y_m + item.length_m / 2,
                                    'font-size': Math.min(size, look.kind === 'warehouse' ? 3.2 : 1.1) });
        text.textContent = look.label;
        group.append(text);
        if (look.sub) {
            const sub = node('text', { class: 'plan-sub', x: item.pos_x_m + item.width_m / 2,
                                       y: item.pos_y_m + item.length_m / 2 + size * 1.1,
                                       'font-size': Math.min(size * 0.6, 1.8) });
            sub.textContent = look.sub;
            group.append(sub);
        }
        const title = node('title');
        title.textContent = look.title || look.label;
        group.append(title);
        if (!this.readOnly) {
            group.addEventListener('pointerdown', (event) => this.grab(event, item));
            group.addEventListener('dblclick', () => this.onOpen && this.onOpen(item));
            group.addEventListener('keydown', (event) => this.nudge(event, item));
        }
        if (item.id === this.selectedId && !this.readOnly && !this.locked && this.rotatable && this.rotatable(item)) {
            group.append(this.handle(item));
        }
        return group;
    }

    /** How full an element is, as a bar along its longer side, in its kind's colour. */
    fill(item, look) {
        const share = Math.min(look.used, 100) / 100;
        const inner = { x: item.pos_x_m + FILL_INSET_M, y: item.pos_y_m + FILL_INSET_M,
                        width: Math.max(0, item.width_m - 2 * FILL_INSET_M),
                        height: Math.max(0, item.length_m - 2 * FILL_INSET_M) };
        // Along the width from the left, or along the length from the bottom.
        const across = item.width_m >= item.length_m;
        const bar = across ? { ...inner, width: inner.width * share }
            : { ...inner, y: inner.y + inner.height * (1 - share), height: inner.height * share };
        return node('rect', { class: 'plan-fill', ...bar, rx: 0.1, fill: look.fill });
    }

    /** The handle above a selected item that turns it with the mouse. */
    handle(item) {
        const centre = centreOf(item);
        const top = item.pos_y_m;
        const reach = Math.max(0.8, Math.min(2, item.width_m / 4));
        const handle = node('g', { class: 'plan-rotate' });
        handle.append(node('line', { x1: centre.x, y1: top, x2: centre.x, y2: top - reach }),
                      node('circle', { cx: centre.x, cy: top - reach, r: 0.45 }));
        const title = node('title');
        title.textContent = 'Arrastra para girar (Mayús: de 15 en 15°)';
        handle.append(title);
        handle.addEventListener('pointerdown', (event) => this.grabHandle(event, item));
        return handle;
    }

    /**
     * Draws an aisle with the mouse: press where it starts and drag along it
     * (its length and direction), release, then move across to open its
     * width and click. Escape stops.
     *
     * @param {Function} onDone - rectangle {pos_x_m, pos_y_m, width_m, length_m, rotation_deg}.
     */
    startDrawing(onDone) {
        this.drawing = { phase: 'start', onDone };
        this.svg.classList.add('is-drawing');
    }

    stopDrawing() {
        this.drawing = null;
        this.svg.classList.remove('is-drawing');
        this.render();
    }

    /** The rectangle being drawn: its first side from start to end, opened to the pointer. */
    drawnRectangle() {
        const { start, end, across = 0 } = this.drawing;
        const along = Math.hypot(end.x - start.x, end.y - start.y);
        const angle = Math.atan2(end.y - start.y, end.x - start.x);
        const normal = { x: -Math.sin(angle), y: Math.cos(angle) };
        const centre = { x: (start.x + end.x) / 2 + (normal.x * across) / 2,
                         y: (start.y + end.y) / 2 + (normal.y * across) / 2 };
        const width = round(along, 0.1);
        const length = round(Math.abs(across), 0.1);
        return { pos_x_m: centre.x - width / 2, pos_y_m: centre.y - length / 2, width_m: width,
                 length_m: length, rotation_deg: round((angle * 180) / Math.PI, 0.1) };
    }

    drawStep(event) {
        const at = this.point(event);
        if (this.drawing.phase === 'start') {
            Object.assign(this.drawing, { phase: 'along', start: at, end: at });
            this.svg.setPointerCapture(event.pointerId);
            return;
        }
        if (this.drawing.phase === 'across') {
            const shape = this.drawnRectangle();
            const { onDone } = this.drawing;
            this.stopDrawing();
            if (shape.length_m >= MIN_DRAWN_M) onDone(shape);
        }
    }

    drawMove(event) {
        const at = this.point(event);
        const { phase, start, end } = this.drawing;
        if (phase === 'along') this.drawing.end = at;
        if (phase === 'across') {
            const along = Math.hypot(end.x - start.x, end.y - start.y) || 1;
            // Signed distance from the first side: the side the pointer is on.
            this.drawing.across = ((end.x - start.x) * (at.y - start.y) - (end.y - start.y) * (at.x - start.x)) / along;
        }
        if (phase !== 'start') this.render();
    }

    drawRelease(event) {
        if (this.drawing.phase !== 'along') return;
        if (this.svg.hasPointerCapture(event.pointerId)) this.svg.releasePointerCapture(event.pointerId);
        const { start, end } = this.drawing;
        if (Math.hypot(end.x - start.x, end.y - start.y) < MIN_DRAWN_M) {
            this.stopDrawing();
            return;
        }
        this.drawing.phase = 'across';
    }

    /** What is being drawn, over the plan. */
    drawingShape() {
        const { start, end, phase } = this.drawing;
        if (phase === 'along') {
            return node('line', { class: 'plan-drawing', x1: start.x, y1: start.y, x2: end.x, y2: end.y });
        }
        const points = corners(this.drawnRectangle()).map((point) => `${point.x},${point.y}`).join(' ');
        return node('polygon', { class: 'plan-drawing', points });
    }

    /** Arrow keys move the selected rectangle half a metre: dragging without a mouse. */
    nudge(event, item) {
        if (this.locked) return;
        const steps = { ArrowLeft: [-SNAP_M, 0], ArrowRight: [SNAP_M, 0], ArrowUp: [0, -SNAP_M], ArrowDown: [0, SNAP_M] };
        if (event.key === 'Enter' && this.onOpen) {
            this.onOpen(item);
            return;
        }
        if (!steps[event.key]) return;
        event.preventDefault();
        const [dx, dy] = steps[event.key];
        const x = Math.min(Math.max(item.pos_x_m + dx, 0), this.width - item.width_m);
        const y = Math.min(Math.max(item.pos_y_m + dy, 0), this.length - item.length_m);
        const probe = { ...item, pos_x_m: x, pos_y_m: y };
        if (this.clashes(probe)) {
            if (this.onBlocked) this.onBlocked(item);
            return;
        }
        if (this.onDrop) this.onDrop(item, x, y);
    }
}
