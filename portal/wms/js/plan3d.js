/**
 * The warehouse in three dimensions: the plan the 2D editor draws — its
 * walls, aisles and elements with their levels and how full each level is —
 * raised to scale and turned with the mouse. It only shows: every change is
 * made on the 2D plan, and this view follows it.
 *
 * Racks are drawn as uprights and beams, shelves as boards, floor zones as
 * marked areas and pallet spots as pallets; each location shows as many
 * loads as its share of volume in use. What a page points out on its plan
 * (where a receipt went, what an order takes out) is outlined, and an
 * order's route is drawn on the floor with its numbered stops. Three.js
 * loads only the first time the view opens, from the import map of
 * index.html.
 *
 * A page adds it with `attachPlan3D` (planSwitch.js).
 */

// What a pallet and its load measure, in metres.
const PALLET = { width: 1.2, depth: 1.0, height: 0.14 };
// Longest span between two uprights of a rack, and between two posts of a shelf.
const RACK_BAY_M = 2.8;
const SHELF_BAY_M = 1.2;
// A carton on a shelf, along the shelf.
const CARTON_M = 0.45;
const LOAD_COLOR = '#c9a372';
const UPRIGHT_COLOR = '#3d5a80';
const WOOD_COLOR = '#b08452';
// The aisle signs float this far above the tallest element.
const SIGN_LIFT_M = 1.2;
const DEFAULT_HEIGHT_M = 6;
// The route: how wide its band on the floor is, and how far above the tallest element its stops float.
const ROUTE_BAND_M = 0.3;
const STOP_LIFT_M = 0.6;
// What the page points out is drawn over everything else, so a rack never hides it.
const ON_TOP = 20;

let THREE = null;
let OrbitControls = null;

/** Loads Three.js once; a second view reuses it. */
async function loadThree() {
    if (!THREE) {
        [THREE, { OrbitControls }] = await Promise.all([
            import('three'), import('three/addons/controls/OrbitControls.js')]);
    }
}

const cssVar = (name, fallback) => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
const escapeText = (text) => String(text ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

/** Where each load stands along a span: `count` places evenly spread, centred. */
const spread = (span, count) => Array.from({ length: count }, (_, i) => -span / 2 + (span / count) * (i + 0.5));

/** How many of `places` hold something, for a share of volume in use (at least one when anything is held). */
const filledOf = (places, pct) => (pct > 0 ? Math.min(places, Math.max(1, Math.round((places * pct) / 100))) : 0);

/** Each level's floor height, from the floor up. */
const levelBases = (heights) => heights.reduce((bases, height, i) => [...bases, i ? bases[i - 1] + heights[i - 1] : 0], []);

export class Plan3D {
    /**
     * @param {object} options
     * @param {HTMLElement} options.host - Where the view goes.
     * @param {object} options.warehouse - width_m, length_m, height_m and outline.
     * @param {Function} options.look - The 2D plan's look of an item: {kind, label, fill, title, sub}.
     * @param {Function} options.typeOf - element → its kind: {code, name, color, has_levels}.
     * @param {Function} [options.onSelect] - item id | null, when an element is clicked.
     * @param {Function} [options.onDrop] - (item | null, event), when something dragged from
     *     the page is dropped on the view: the element under the pointer, or none.
     */
    constructor({ host, warehouse, look, typeOf, onSelect, onDrop }) {
        Object.assign(this, { host, warehouse, look, typeOf, onSelect, onDrop });
        this.items = [];
        this.stock = new Map();
        this.extras = { route: [], marked: [] };
        this.selectedId = null;
        this.frame = null;
        this.pickables = [];
    }

    /** An item as this view draws it, from the 2D plan's look and its kind. */
    describe(item) {
        const look = this.look(item);
        if (look.kind === 'aisle') return { kind: 'aisle', label: look.label, title: look.title || look.label };
        const type = this.typeOf(item) || {};
        return { kind: 'element', label: look.label, code: type.code, typeName: type.name || '', sub: look.sub || '',
                 color: /^#[0-9a-f]{6}$/i.test(look.fill || '') ? look.fill : type.color || '#8796a6',
                 hasLevels: Boolean(type.has_levels) };
    }

    /** Builds the scene; false when the 3D library could not load. */
    async start() {
        this.host.innerHTML = '<p class="plan3d-message">Cargando la vista 3D…</p>';
        try {
            await loadThree();
        } catch (error) {
            this.host.innerHTML = '<p class="plan3d-message">No se pudo cargar la vista 3D: revisa la conexión y vuelve a abrirla.</p>';
            return false;
        }
        this.host.innerHTML = `
            <canvas class="plan3d-canvas" aria-label="Almacén en 3D"></canvas>
            <div class="plan3d-tools">
                <button type="button" class="btn btn-ghost btn-small" data-camera="general">Vista general</button>
                <button type="button" class="btn btn-ghost btn-small" data-camera="top">Planta</button>
                <button type="button" class="btn btn-ghost btn-small" data-camera="spin" aria-pressed="false">Girar</button>
                <button type="button" class="btn btn-ghost btn-small" data-camera="in" aria-label="Acercar">＋</button>
                <button type="button" class="btn btn-ghost btn-small" data-camera="out" aria-label="Alejar">－</button>
            </div>
            <p class="plan3d-hint">Arrastra para girar · rueda o ＋/－ para acercar · clic derecho para desplazar · clic en un elemento para verlo, doble clic para acercarte</p>
            <div class="plan3d-tip" hidden></div>`;
        this.canvas = this.host.querySelector('canvas');
        this.tip = this.host.querySelector('.plan3d-tip');
        this.renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true });
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        this.renderer.shadowMap.enabled = true;
        this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
        this.scene = new THREE.Scene();
        this.camera = new THREE.PerspectiveCamera(42, 1, 0.1, 2000);
        this.controls = new OrbitControls(this.camera, this.canvas);
        Object.assign(this.controls, { enableDamping: true, dampingFactor: 0.08, maxPolarAngle: Math.PI * 0.49,
                                       minDistance: 2, autoRotateSpeed: 0.6 });
        this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a96a3, 1.5));
        this.sun = new THREE.DirectionalLight(0xffffff, 2.1);
        this.sun.castShadow = true;
        this.sun.shadow.mapSize.set(2048, 2048);
        this.sun.shadow.bias = -0.0006;
        this.scene.add(this.sun, this.sun.target);
        this.content = new THREE.Group();
        this.scene.add(this.content);
        this.wire();
        this.resizer = new ResizeObserver(() => this.resize());
        this.resizer.observe(this.host);
        this.resize();
        this.build();
        this.aim('general', false);
        const loop = () => {
            // A page that replaced the view leaves it behind: it stops on its own.
            if (!this.canvas.isConnected) {
                this.dispose();
                return;
            }
            this.frame = requestAnimationFrame(loop);
            if (this.host.hidden) return;
            this.tween();
            this.controls.update();
            this.renderer.render(this.scene, this.camera);
        };
        loop();
        return true;
    }

    /** The plan changed in the editor: the view rebuilds from it. */
    setItems(items) {
        this.items = items;
        if (this.renderer) this.build();
    }

    /** What each location holds, by label id: the loads drawn on each level. */
    setStock(byLabel) {
        this.stock = byLabel;
        if (this.renderer) this.build();
    }

    /** What the page points out: an order's route and the elements it outlines. */
    setExtras(extras) {
        if (JSON.stringify(extras) === JSON.stringify(this.extras)) return;
        this.extras = extras;
        if (this.renderer) this.build();
    }

    /** A line for the user over the view, in place of the usage hint. */
    notice(text) {
        const hint = this.host.querySelector('.plan3d-hint');
        if (hint) hint.textContent = text;
    }

    /** Marks an element (or nothing) as the editor's selection. */
    select(id) {
        this.selectedId = id;
        if (this.renderer) this.mark();
    }

    dispose() {
        if (this.frame) cancelAnimationFrame(this.frame);
        this.frame = null;
        if (this.resizer) this.resizer.disconnect();
        if (this.controls) this.controls.dispose();
        if (this.content) this.clear(this.content);
        if (this.renderer) this.renderer.dispose();
        this.renderer = null;
    }

    /* ------------------------------------------------------------ build */

    clear(group) {
        group.traverse((node) => {
            if (node.geometry) node.geometry.dispose();
            const materials = Array.isArray(node.material) ? node.material : [node.material];
            materials.forEach((material) => {
                if (!material) return;
                if (material.map) material.map.dispose();
                material.dispose();
            });
        });
        group.clear();
    }

    colors() {
        return {
            floor: cssVar('--plan-floor', '#fbfcfe'), grid: cssVar('--plan-grid-major', '#cfdbea'),
            wall: cssVar('--plan-warehouse-line', '#2f6fb5'), aisle: cssVar('--plan-aisle', '#f3f0e2'),
            stripe: cssVar('--plan-aisle-stripe', '#e2d9b0'), aisleLine: cssVar('--plan-aisle-line', '#c9b97a'),
            selected: cssVar('--plan-selected', '#12796f'), ground: cssVar('--border', '#dfe5ec'),
            sky: cssVar('--bg-alt', '#eef3f9')
        };
    }

    /** The walls as a closed list of points on the plan. */
    outline() {
        const { width_m: width, length_m: length, outline } = this.warehouse;
        return outline?.length >= 3 ? outline
            : [{ x: 0, y: 0 }, { x: width, y: 0 }, { x: width, y: length }, { x: 0, y: length }];
    }

    build() {
        this.clear(this.content);
        this.pickables = [];
        this.palette = this.colors();
        const { width_m: width, length_m: length } = this.warehouse;
        this.scene.background = new THREE.Color(this.palette.sky);
        this.scene.fog = new THREE.Fog(this.palette.sky, Math.max(width, length) * 2.5, Math.max(width, length) * 6);
        this.parts = { uprights: [], beams: [], boards: [], pallets: [], loads: [] };
        this.drawFloor();
        this.items.filter((item) => this.describe(item).kind === 'aisle').forEach((item) => this.drawAisle(item));
        this.items.filter((item) => this.describe(item).kind !== 'aisle').forEach((item) => this.drawElement(item));
        this.flushParts();
        this.drawSigns();
        this.drawMarks();
        this.drawRoute();
        this.placeSun();
        this.mark();
    }

    drawFloor() {
        const { width_m: width, length_m: length } = this.warehouse;
        const wallHeight = this.warehouse.height_m || DEFAULT_HEIGHT_M;
        const points = this.outline();
        const ground = new THREE.Mesh(new THREE.PlaneGeometry(width * 5 + 60, length * 5 + 60),
            new THREE.MeshStandardMaterial({ color: this.palette.ground, roughness: 1 }));
        ground.rotation.x = -Math.PI / 2;
        ground.position.set(width / 2, -0.02, length / 2);
        ground.receiveShadow = true;
        // The floor carries the grid as its texture, so the grid ends at the walls whatever their shape.
        const shape = new THREE.Shape(points.map((point) => new THREE.Vector2(point.x, point.y)));
        const floor = new THREE.Mesh(new THREE.ShapeGeometry(shape).rotateX(Math.PI / 2),
            new THREE.MeshStandardMaterial({ map: this.grid(Math.max(width, length) > 80 ? 5 : 1), roughness: 0.9,
                                             side: THREE.DoubleSide }));
        floor.receiveShadow = true;
        this.content.add(ground, floor);
        // A low kerb, a light wall above it and a column at each corner.
        const kerbHeight = Math.min(0.6, wallHeight);
        const kerbMaterial = new THREE.MeshStandardMaterial({ color: '#b3bec9', roughness: 1 });
        const wallMaterial = new THREE.MeshStandardMaterial({ color: this.palette.wall, transparent: true, opacity: 0.07,
                                                              depthWrite: false, side: THREE.DoubleSide });
        const columnMaterial = new THREE.MeshStandardMaterial({ color: '#8796a6', metalness: 0.4, roughness: 0.5 });
        points.forEach((point, i) => {
            const next = points[(i + 1) % points.length];
            const span = Math.hypot(next.x - point.x, next.y - point.y);
            const angle = -Math.atan2(next.y - point.y, next.x - point.x);
            const centre = [(point.x + next.x) / 2, (point.y + next.y) / 2];
            const kerb = new THREE.Mesh(this.box(), kerbMaterial);
            kerb.scale.set(span, kerbHeight, 0.2);
            kerb.position.set(centre[0], 0, centre[1]);
            kerb.rotation.y = angle;
            kerb.castShadow = kerb.receiveShadow = true;
            const wall = new THREE.Mesh(this.box(), wallMaterial);
            wall.scale.set(span, wallHeight - kerbHeight, 0.2);
            wall.position.set(centre[0], kerbHeight, centre[1]);
            wall.rotation.y = angle;
            const column = new THREE.Mesh(this.box(), columnMaterial);
            column.scale.set(0.35, wallHeight, 0.35);
            column.position.set(point.x, 0, point.y);
            this.content.add(kerb, wall, column);
        });
        const top = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(
            points.map((point) => new THREE.Vector3(point.x, wallHeight, point.y))),
            new THREE.LineBasicMaterial({ color: this.palette.wall, transparent: true, opacity: 0.45 }));
        this.content.add(top);
    }

    /**
     * The floor's grid: a line every `step` metres, stronger every five. The
     * floor's texture coordinates are its metres, so one tile covers five steps.
     */
    grid(step) {
        const size = 500;
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = size;
        const context = canvas.getContext('2d');
        context.fillStyle = this.palette.floor;
        context.fillRect(0, 0, size, size);
        for (let k = 0; k < 5; k++) {
            context.fillStyle = this.palette.grid;
            context.globalAlpha = k ? 0.35 : 0.9;
            const at = (size / 5) * k;
            context.fillRect(at, 0, k ? 2 : 4, size);
            context.fillRect(0, at, size, k ? 2 : 4);
        }
        const texture = new THREE.CanvasTexture(canvas);
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
        texture.repeat.set(1 / (step * 5), 1 / (step * 5));
        texture.anisotropy = 8;
        return texture;
    }

    /** A unit box standing on the floor: scaled and placed by whoever uses it. */
    box() {
        return new THREE.BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
    }

    /** The matrix of an item: its centre on the plan, turned as it stands. */
    frameOf(item) {
        const matrix = new THREE.Matrix4();
        matrix.compose(new THREE.Vector3(item.pos_x_m + item.width_m / 2, 0, item.pos_y_m + item.length_m / 2),
            new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), (-(item.rotation_deg || 0) * Math.PI) / 180),
            new THREE.Vector3(1, 1, 1));
        return matrix;
    }

    drawAisle(item) {
        const texture = this.stripes();
        texture.repeat.set(item.width_m, item.length_m);
        const plane = new THREE.Mesh(new THREE.PlaneGeometry(item.width_m, item.length_m).rotateX(-Math.PI / 2),
            new THREE.MeshStandardMaterial({ map: texture, roughness: 0.9, transparent: true, opacity: 0.85, depthWrite: false }));
        plane.applyMatrix4(this.frameOf(item));
        plane.position.y = 0.01;
        plane.receiveShadow = true;
        const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
            [-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => new THREE.Vector3((a * item.width_m) / 2, 0.015, (b * item.length_m) / 2))),
            new THREE.LineBasicMaterial({ color: this.palette.aisleLine }));
        edge.applyMatrix4(this.frameOf(item));
        this.content.add(plane, edge);
    }

    /** The aisle's floor marking: diagonal stripes, one per metre. */
    stripes() {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 64;
        const context = canvas.getContext('2d');
        context.fillStyle = this.palette.aisle;
        context.fillRect(0, 0, 64, 64);
        context.strokeStyle = this.palette.stripe;
        context.lineWidth = 14;
        [-64, 0, 64].forEach((offset) => {
            context.beginPath();
            context.moveTo(offset, 64);
            context.lineTo(offset + 64, 0);
            context.stroke();
        });
        const texture = new THREE.CanvasTexture(canvas);
        texture.colorSpace = THREE.SRGBColorSpace;
        texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
        return texture;
    }

    /** How full each level of an element is, from the floor up. */
    levelsOf(item) {
        return (item.level_heights || [1.5]).map((height, i) => {
            const spot = item.locations?.[i];
            const held = spot ? this.stock.get(spot.label_id) : null;
            return { height, pct: held ? held.used_volume_pct : 0, code: spot?.code || null };
        });
    }

    drawElement(item) {
        const look = this.describe(item);
        const frame = this.frameOf(item);
        const levels = this.levelsOf(item);
        const along = item.width_m >= item.length_m;
        const span = along ? item.width_m : item.length_m;
        const depth = along ? item.length_m : item.width_m;
        // A place along the long side and across the short one, to the element's own axes.
        const put = (list, a, y, b, sa, sy, sb, color) => {
            const local = new THREE.Matrix4().compose(
                new THREE.Vector3(along ? a : b, y, along ? b : a), new THREE.Quaternion(),
                new THREE.Vector3(along ? sa : sb, sy, along ? sb : sa));
            list.push({ matrix: new THREE.Matrix4().multiplyMatrices(frame, local), color, id: item.id });
        };
        const height = levels.reduce((sum, level) => sum + level.height, 0);
        if (look.hasLevels && look.code === 'SHELF') this.shelf(put, levels, span, depth, look.color);
        else if (look.hasLevels) this.rack(put, levels, span, depth, look.color);
        else if (look.code === 'FLOOR') this.floorZone(item, frame, put, levels, look.color);
        else this.palletSpot(put, levels, span, depth, item.capacity_pallets);
        // An invisible box the pointer finds: the element as a whole.
        const hit = new THREE.Mesh(this.box(), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }));
        hit.scale.set(item.width_m, Math.max(height, 0.3), item.length_m);
        hit.applyMatrix4(frame);
        hit.userData = { id: item.id, height: Math.max(height, 0.3) };
        this.pickables.push(hit);
        this.content.add(hit);
    }

    /** Pallet racking: uprights, a pair of beams under each level above the floor, and its loads. */
    rack(put, levels, span, depth, color) {
        const bays = Math.max(1, Math.ceil(span / RACK_BAY_M));
        const posts = Array.from({ length: bays + 1 }, (_, k) => -span / 2 + (span / bays) * k);
        const total = levels.reduce((sum, level) => sum + level.height, 0);
        const sides = [-depth / 2 + 0.05, depth / 2 - 0.05];
        const bases = levelBases(levels.map((level) => level.height));
        posts.forEach((a) => sides.forEach((b) => put(this.parts.uprights, a, 0, b, 0.08, total, 0.08)));
        // Ties across each frame, so a frame reads as one piece.
        posts.forEach((a) => {
            for (let y = 0.3; y < total; y += 1.2) put(this.parts.uprights, a, y, 0, 0.04, 0.04, depth - 0.1);
        });
        [...bases.slice(1), total - 0.12].forEach((y) => {
            for (let k = 0; k < bays; k++) {
                sides.forEach((b) => put(this.parts.beams, (posts[k] + posts[k + 1]) / 2, y - 0.12, b,
                    span / bays - 0.08, 0.12, 0.05, color));
            }
        });
        levels.forEach((level, i) => {
            const places = Math.max(1, Math.round(span / (PALLET.width + 0.15)));
            const filled = filledOf(places, level.pct);
            spread(span, places).slice(0, filled).forEach((a, k) => {
                this.pallet(put, a, bases[i], 0, Math.min(PALLET.width, span / places - 0.1), Math.min(PALLET.depth, depth - 0.1),
                    Math.min(level.height - 0.3, 1.5), k);
            });
        });
    }

    /** Shelving: posts, a board at each level and on top, and cartons on each board. */
    shelf(put, levels, span, depth, color) {
        const bays = Math.max(1, Math.ceil(span / SHELF_BAY_M));
        const total = levels.reduce((sum, level) => sum + level.height, 0);
        const bases = levelBases(levels.map((level) => level.height));
        for (let k = 0; k <= bays; k++) {
            const a = -span / 2 + (span / bays) * k;
            [-depth / 2 + 0.03, depth / 2 - 0.03].forEach((b) => put(this.parts.uprights, a, 0, b, 0.05, total, 0.05));
        }
        [...bases.map((y) => y + 0.08), total - 0.03].forEach((y) => put(this.parts.boards, 0, y, 0, span, 0.03, depth, color));
        levels.forEach((level, i) => {
            const places = Math.max(1, Math.floor(span / CARTON_M));
            const filled = filledOf(places, level.pct);
            const size = Math.min(span / places - 0.05, CARTON_M - 0.05);
            spread(span, places).slice(0, filled).forEach((a, k) => {
                put(this.parts.loads, a, bases[i] + 0.11, 0, size, Math.max(0.1, (level.height - 0.15) * 0.7), depth * 0.8, this.cardboard(k));
            });
        });
    }

    /** A floor zone: its area marked in its kind's colour, with pallets on it as full as it is. */
    floorZone(item, frame, put, levels, color) {
        const plate = new THREE.Mesh(new THREE.PlaneGeometry(item.width_m, item.length_m).rotateX(-Math.PI / 2),
            new THREE.MeshStandardMaterial({ color, transparent: true, opacity: 0.32, depthWrite: false }));
        plate.applyMatrix4(frame);
        plate.position.y = 0.012;
        const edge = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([
            [-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => new THREE.Vector3((a * item.width_m) / 2, 0.02, (b * item.length_m) / 2))),
            new THREE.LineBasicMaterial({ color }));
        edge.applyMatrix4(frame);
        this.content.add(plate, edge);
        const along = item.width_m >= item.length_m;
        const span = along ? item.width_m : item.length_m;
        const depth = along ? item.length_m : item.width_m;
        const rows = Math.max(1, Math.floor(depth / (PALLET.depth + 0.3)));
        const columns = Math.max(1, Math.floor(span / (PALLET.width + 0.3)));
        const filled = filledOf(rows * columns, levels[0].pct);
        const across = spread(depth, rows);
        spread(span, columns).forEach((a, column) => across.forEach((b, row) => {
            const k = column * rows + row;
            if (k < filled) this.pallet(put, a, 0, b, PALLET.width, PALLET.depth, Math.min(levels[0].height * 0.8, 1.5), k);
        }));
    }

    /** Pallet spots on the floor: the pallets, loaded as full as the spot is. */
    palletSpot(put, levels, span, depth, capacity) {
        const places = capacity > 0 ? capacity : Math.max(1, Math.round(span / (PALLET.width + 0.1)));
        const filled = filledOf(places, levels[0].pct);
        spread(span, places).forEach((a, k) => {
            const width = Math.min(PALLET.width, span / places - 0.05);
            if (k < filled) this.pallet(put, a, 0, 0, width, Math.min(PALLET.depth, depth), Math.min(levels[0].height * 0.85, 1.5), k);
            else put(this.parts.pallets, a, 0, 0, width, PALLET.height, Math.min(PALLET.depth, depth));
        });
    }

    /** One pallet with its wrapped load on top. */
    pallet(put, a, y, b, width, depth, loadHeight, k) {
        put(this.parts.pallets, a, y, b, width, PALLET.height, depth);
        put(this.parts.loads, a, y + PALLET.height, b, width * 0.94, Math.max(0.2, loadHeight), depth * 0.95, this.cardboard(k));
    }

    /** The load's colour, a little different from its neighbour so the loads read apart. */
    cardboard(k) {
        const color = new THREE.Color(LOAD_COLOR);
        color.offsetHSL(0, 0, ((k * 37) % 7 - 3) * 0.012);
        return color;
    }

    /** Draws every part of a kind at once, one instance each. */
    flushParts() {
        const plain = (color, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0.05, ...extra });
        const kinds = [
            ['uprights', plain(UPRIGHT_COLOR, { metalness: 0.35, roughness: 0.5 })],
            ['beams', plain('#ffffff', { metalness: 0.3, roughness: 0.5 })],
            ['boards', plain('#ffffff', { roughness: 0.6 })],
            ['pallets', plain(WOOD_COLOR, { roughness: 0.9 })],
            ['loads', plain('#ffffff', { roughness: 0.8 })]
        ];
        kinds.forEach(([kind, material]) => {
            const list = this.parts[kind];
            if (!list.length) {
                material.dispose();
                return;
            }
            const mesh = new THREE.InstancedMesh(this.box(), material, list.length);
            const color = new THREE.Color();
            list.forEach((part, i) => {
                mesh.setMatrixAt(i, part.matrix);
                if (kind === 'beams' || kind === 'boards' || kind === 'loads') mesh.setColorAt(i, color.set(part.color || '#ffffff'));
            });
            mesh.castShadow = mesh.receiveShadow = true;
            this.content.add(mesh);
        });
    }

    /** The aisles' names, floating over them. */
    drawSigns() {
        const tallest = Math.max(1.5, ...this.items.filter((item) => this.describe(item).kind !== 'aisle')
            .map((item) => (item.level_heights || [0]).reduce((sum, height) => sum + height, 0)));
        this.tallest = tallest;
        this.items.filter((item) => this.describe(item).kind === 'aisle').forEach((item) => {
            const sprite = this.sign(this.describe(item).label);
            sprite.position.set(item.pos_x_m + item.width_m / 2, tallest + SIGN_LIFT_M, item.pos_y_m + item.length_m / 2);
            this.content.add(sprite);
        });
    }

    sign(text, background = this.palette.wall, height = null) {
        const canvas = document.createElement('canvas');
        const context = canvas.getContext('2d');
        const font = '700 56px system-ui, "Segoe UI", sans-serif';
        context.font = font;
        canvas.width = Math.ceil(context.measureText(text).width) + 48;
        canvas.height = 92;
        context.fillStyle = background;
        context.beginPath();
        context.roundRect(0, 0, canvas.width, canvas.height, 18);
        context.fill();
        context.font = font;
        context.fillStyle = '#ffffff';
        context.textAlign = 'center';
        context.textBaseline = 'middle';
        context.fillText(text, canvas.width / 2, canvas.height / 2 + 2);
        const texture = new THREE.CanvasTexture(canvas);
        texture.colorSpace = THREE.SRGBColorSpace;
        const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture }));
        const size = height || Math.max(0.6, Math.min(this.warehouse.width_m, this.warehouse.length_m) / 30);
        sprite.scale.set((size * canvas.width) / canvas.height, size, 1);
        return sprite;
    }

    placeSun() {
        const { width_m: width, length_m: length } = this.warehouse;
        const reach = Math.max(width, length) * 0.75 + 5;
        this.sun.position.set(width * 0.2, reach * 1.6, -length * 0.4);
        this.sun.target.position.set(width / 2, 0, length / 2);
        Object.assign(this.sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: reach * 4 });
        this.sun.shadow.camera.updateProjectionMatrix();
    }

    /** The selection's outline, around the whole element. */
    mark() {
        if (this.highlight) {
            this.scene.remove(this.highlight);
            this.highlight.geometry.dispose();
            this.highlight.material.dispose();
            this.highlight = null;
        }
        const hit = this.pickables.find((one) => one.userData.id === this.selectedId);
        if (!hit) return;
        this.highlight = new THREE.LineSegments(new THREE.EdgesGeometry(this.box()),
            new THREE.LineBasicMaterial({ color: this.palette.selected, depthTest: false }));
        this.highlight.renderOrder = 10;
        this.highlight.matrixAutoUpdate = false;
        hit.updateMatrixWorld(true);
        this.highlight.matrix.copy(hit.matrixWorld).multiply(new THREE.Matrix4().makeScale(1.02, 1.04, 1.02));
        this.scene.add(this.highlight);
    }

    /** The elements the page points out, outlined in the plan's colour for them. */
    drawMarks() {
        const marked = new Set(this.extras.marked);
        this.pickables.filter((hit) => marked.has(hit.userData.id)).forEach((hit) => {
            hit.updateMatrixWorld(true);
            const matrix = hit.matrixWorld.clone().multiply(new THREE.Matrix4().makeScale(1.03, 1.03, 1.03));
            const outline = new THREE.LineSegments(new THREE.EdgesGeometry(this.box()),
                new THREE.LineBasicMaterial({ color: this.palette.selected, depthTest: false }));
            const glow = new THREE.Mesh(this.box(), new THREE.MeshBasicMaterial({
                color: this.palette.selected, transparent: true, opacity: 0.18, depthWrite: false }));
            [outline, glow].forEach((shape) => {
                shape.matrixAutoUpdate = false;
                shape.matrix.copy(matrix);
                shape.renderOrder = ON_TOP;
                this.content.add(shape);
            });
        });
    }

    /** An order's route: a band on the floor from stop to stop, each stop numbered. */
    drawRoute() {
        const stops = this.extras.route;
        if (!stops.length) return;
        const band = new THREE.MeshBasicMaterial({ color: this.palette.selected, transparent: true, opacity: 0.85,
                                                   depthTest: false });
        const lift = (this.tallest || 1.5) + STOP_LIFT_M;
        stops.slice(1).forEach((stop, i) => {
            const from = stops[i];
            const span = Math.hypot(stop.x - from.x, stop.y - from.y);
            if (!span) return;
            const piece = new THREE.Mesh(new THREE.PlaneGeometry(span, ROUTE_BAND_M).rotateX(-Math.PI / 2), band);
            piece.position.set((from.x + stop.x) / 2, 0.03, (from.y + stop.y) / 2);
            piece.rotation.y = -Math.atan2(stop.y - from.y, stop.x - from.x);
            piece.renderOrder = ON_TOP;
            this.content.add(piece);
        });
        stops.forEach((stop, i) => {
            const disc = new THREE.Mesh(new THREE.CircleGeometry(0.45, 24).rotateX(-Math.PI / 2), band);
            disc.position.set(stop.x, 0.035, stop.y);
            disc.renderOrder = ON_TOP;
            const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, lift, 8),
                new THREE.MeshBasicMaterial({ color: this.palette.selected }));
            pin.position.set(stop.x, lift / 2, stop.y);
            const number = this.sign(String(i + 1), this.palette.selected, 0.8);
            number.position.set(stop.x, lift + 0.4, stop.y);
            number.material.depthTest = false;
            number.renderOrder = ON_TOP;
            this.content.add(disc, pin, number);
        });
    }

    /* ----------------------------------------------------------- camera */

    aim(view, animate = true) {
        const { width_m: width, length_m: length } = this.warehouse;
        const size = Math.hypot(width, length);
        // Far enough for the whole warehouse to fit the view, across its width as well as its height.
        const aspect = this.host.clientWidth / Math.max(1, this.host.clientHeight);
        const fit = (size / 2 / Math.tan((this.camera.fov * Math.PI) / 360)) * Math.max(1, 1.5 / aspect);
        const target = new THREE.Vector3(width / 2, 0, length / 2);
        const position = view === 'top'
            ? new THREE.Vector3(width / 2, fit, length / 2 + 0.01)
            : target.clone().add(new THREE.Vector3(-0.42, 0.62, 0.66).normalize().multiplyScalar(fit * 0.68));
        this.controls.maxDistance = size * 4;
        if (!animate) {
            this.camera.position.copy(position);
            this.controls.target.copy(target);
            return;
        }
        this.flight = { from: this.camera.position.clone(), fromTarget: this.controls.target.clone(),
                        to: position, toTarget: target, t: 0 };
    }

    /** Comes closer to (or goes away from) what the view is looking at. */
    zoom(factor) {
        const offset = this.camera.position.clone().sub(this.controls.target).multiplyScalar(factor);
        const distance = Math.min(Math.max(offset.length(), this.controls.minDistance), this.controls.maxDistance);
        this.flight = { from: this.camera.position.clone(), fromTarget: this.controls.target.clone(),
                        to: this.controls.target.clone().add(offset.setLength(distance)),
                        toTarget: this.controls.target.clone(), t: 0 };
    }

    /** Looks at one element from close by, keeping the side the view was looking from. */
    focus(item) {
        const hit = this.pickables.find((one) => one.userData.id === item.id);
        const height = hit ? hit.userData.height : 1;
        const target = new THREE.Vector3(item.pos_x_m + item.width_m / 2, height / 2, item.pos_y_m + item.length_m / 2);
        const reach = Math.max(4, Math.max(item.width_m, item.length_m, height) * 1.8);
        const direction = this.camera.position.clone().sub(this.controls.target).normalize();
        this.flight = { from: this.camera.position.clone(), fromTarget: this.controls.target.clone(),
                        to: target.clone().add(direction.multiplyScalar(reach)), toTarget: target, t: 0 };
    }

    tween() {
        if (!this.flight) return;
        this.flight.t = Math.min(1, this.flight.t + 1 / 70);
        const k = this.flight.t < 0.5 ? 4 * this.flight.t ** 3 : 1 - (-2 * this.flight.t + 2) ** 3 / 2;
        this.camera.position.lerpVectors(this.flight.from, this.flight.to, k);
        this.controls.target.lerpVectors(this.flight.fromTarget, this.flight.toTarget, k);
        if (this.flight.t >= 1) this.flight = null;
    }

    resize() {
        const width = this.host.clientWidth;
        const height = this.host.clientHeight;
        if (!width || !height || !this.renderer) return;
        this.renderer.setSize(width, height, false);
        this.camera.aspect = width / height;
        this.camera.updateProjectionMatrix();
    }

    /* ------------------------------------------------------- the pointer */

    hitAt(event) {
        const rect = this.canvas.getBoundingClientRect();
        const pointer = new THREE.Vector2(((event.clientX - rect.left) / rect.width) * 2 - 1,
                                          -((event.clientY - rect.top) / rect.height) * 2 + 1);
        const raycaster = new THREE.Raycaster();
        raycaster.setFromCamera(pointer, this.camera);
        const hit = raycaster.intersectObjects(this.pickables, false)[0];
        return hit ? this.items.find((item) => item.id === hit.object.userData.id) || null : null;
    }

    wire() {
        this.host.querySelectorAll('[data-camera]').forEach((button) => button.addEventListener('click', () => {
            if (button.dataset.camera === 'spin') {
                this.controls.autoRotate = !this.controls.autoRotate;
                button.setAttribute('aria-pressed', String(this.controls.autoRotate));
                return;
            }
            if (button.dataset.camera === 'in' || button.dataset.camera === 'out') {
                this.zoom(button.dataset.camera === 'in' ? 0.7 : 1 / 0.7);
                return;
            }
            this.aim(button.dataset.camera);
        }));
        let down = null;
        this.canvas.addEventListener('pointerdown', (event) => {
            down = [event.clientX, event.clientY];
            this.flight = null;
        });
        this.canvas.addEventListener('pointerup', (event) => {
            // A drag turns the view; only a click selects.
            if (!down || Math.hypot(event.clientX - down[0], event.clientY - down[1]) > 5) return;
            const item = this.hitAt(event);
            if (this.onSelect) this.onSelect(item ? item.id : null);
        });
        this.canvas.addEventListener('pointermove', (event) => {
            if (event.pointerType !== 'mouse' || event.buttons) return;
            this.hover(event);
        });
        this.canvas.addEventListener('pointerleave', () => { this.tip.hidden = true; });
        // A double click comes close to the element under the pointer.
        this.canvas.addEventListener('dblclick', (event) => {
            const item = this.hitAt(event);
            if (item) this.focus(item);
        });
        if (this.onDrop) {
            this.canvas.addEventListener('dragover', (event) => event.preventDefault());
            this.canvas.addEventListener('drop', (event) => {
                event.preventDefault();
                this.onDrop(this.hitAt(event), event);
            });
        }
    }

    hover(event) {
        const item = this.hitAt(event);
        this.canvas.style.cursor = item ? 'pointer' : '';
        if (!item) {
            this.tip.hidden = true;
            return;
        }
        const look = this.describe(item);
        const levels = this.levelsOf(item).filter((level) => level.code);
        this.tip.innerHTML = `<strong>${escapeText(look.label)} · ${escapeText(look.typeName)}</strong>${
            look.sub ? `<span class="plan3d-tip-sub">${escapeText(look.sub)}</span>` : ''}${levels.map((level) =>
            `<span>${escapeText(level.code)} · ${Math.round(level.pct)} % lleno</span>`).join('')}`;
        this.tip.hidden = false;
        const rect = this.host.getBoundingClientRect();
        let left = event.clientX - rect.left + 14;
        let top = event.clientY - rect.top + 14;
        if (left + this.tip.offsetWidth > rect.width) left -= this.tip.offsetWidth + 28;
        if (top + this.tip.offsetHeight > rect.height) top -= this.tip.offsetHeight + 28;
        this.tip.style.left = `${left}px`;
        this.tip.style.top = `${top}px`;
    }
}
