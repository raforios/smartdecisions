/**
 * The WMS data the pages read and write.
 *
 * Facilities, warehouses and the history of a facility's plan come from the
 * `wms` service (`services/WmsService.js`), shaped here the way the pages
 * read them. The inside of a warehouse (aisles and elements) and its own
 * history stay in this browser until their step moves them to the service.
 */
import { assignAisles } from './codes.js';
import { fromPlane } from './geo.js';
import { WmsService } from './services/WmsService.js';

const STATE_KEY = 'wms_demo_state';

/** The element catalog: adding a type here adds it to the editor. */
const ELEMENT_TYPES = [
    { code: 'RACK', name: 'Rack', code_letter: 'R', has_levels: true, color: '#2f6fb5',
      default_size: { width_m: 6, length_m: 1.2, height_m: 6 }, default_levels: 4 },
    { code: 'SHELF', name: 'Estante', code_letter: 'E', has_levels: true, color: '#12796f',
      default_size: { width_m: 3, length_m: 0.6, height_m: 2.2 }, default_levels: 5 },
    { code: 'PALLET', name: 'Palet en piso', code_letter: 'T', has_levels: false, color: '#a06a12',
      default_size: { width_m: 1.2, length_m: 1, height_m: 1.5 }, default_levels: 1 },
    { code: 'FLOOR', name: 'Piso', code_letter: 'Z', has_levels: false, color: '#6b7590',
      default_size: { width_m: 6, length_m: 4, height_m: 0 }, default_levels: 1 }
];

const newId = () => (crypto.randomUUID ? crypto.randomUUID()
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`);

/** A sample warehouse: four aisles across, racks on both sides of each. */
function sampleWarehouseLayout(warehouseId) {
    const aisles = [];
    const elements = [];
    for (let index = 0; index < 4; index += 1) {
        const top = 4 + index * 7.4;
        const aisle = { id: newId(), warehouse_id: warehouseId, number: index + 1, name: `Pasillo ${index + 1}`,
                        pos_x_m: 4, pos_y_m: top + 1.2, width_m: 48, length_m: 3.5, bay_m: 6 };
        aisles.push(aisle);
        for (let slot = 0; slot < 8; slot += 1) {
            [top, top + 4.7].forEach((y) => elements.push({
                id: newId(), warehouse_id: warehouseId, type: 'RACK', levels: 4,
                pos_x_m: 4 + slot * 6, pos_y_m: y, width_m: 6, length_m: 1.2, height_m: 6,
                capacity_pallets: 2, capacity_weight_kg: 2000
            }));
        }
    }
    for (let slot = 0; slot < 6; slot += 1) {
        elements.push({ id: newId(), warehouse_id: warehouseId, type: 'FLOOR', levels: 1,
                        pos_x_m: 4 + slot * 8, pos_y_m: 35, width_m: 6, length_m: 4, height_m: 0,
                        capacity_pallets: 12, capacity_weight_kg: 12000 });
    }
    // Numbered as the editor numbers them: by aisle and bay.
    return { aisles, elements: assignAisles(elements, aisles) };
}

/** The sample site: an irregular plot of about 130 × 90 m around its pin. */
const SAMPLE_PIN = { lat: -17.39, lng: -66.16 };
const SAMPLE_CODE = 'PLANTA-01';
const SAMPLE_OUTLINE_M = [{ x: -65, y: -45 }, { x: 60, y: -45 }, { x: 65, y: 10 },
                          { x: 40, y: 45 }, { x: -65, y: 45 }];
// Outlines in metres around the pin; the third one is not a rectangle.
const SAMPLE_WAREHOUSES = [
    { name: 'Producto terminado', height_m: 9,
      outline: [{ x: -57, y: -37 }, { x: -1, y: -37 }, { x: -1, y: 5 }, { x: -57, y: 5 }] },
    { name: 'Materia prima', height_m: 8,
      outline: [{ x: 7, y: -37 }, { x: 43, y: -37 }, { x: 43, y: -7 }, { x: 7, y: -7 }] },
    { name: 'Despacho', height_m: 6,
      outline: [{ x: 7, y: 3 }, { x: 37, y: 3 }, { x: 37, y: 13 }, { x: 27, y: 21 }, { x: 7, y: 21 }] }
];

/** What stays in the browser: the inside of each warehouse and its versions. */
function read() {
    try {
        const stored = JSON.parse(localStorage.getItem(STATE_KEY) || 'null');
        if (stored && stored.layouts) return { layouts: stored.layouts, versions: (stored.versions || [])
            .filter((one) => one.scope === 'WAREHOUSE') };
    } catch (error) {
        // Unreadable or blocked storage: start with empty warehouses.
    }
    return { layouts: {}, versions: [] };
}

function write(state) {
    try {
        localStorage.setItem(STATE_KEY, JSON.stringify(state));
    } catch (error) {
        // Storage blocked: the session keeps working, it just is not remembered.
    }
}

const clone = (value) => JSON.parse(JSON.stringify(value));

export async function elementTypes() {
    return clone(ELEMENT_TYPES);
}

/** A facility the way the pages read it: string ids, measures at the top. */
function facilityOf(api) {
    return {
        id: String(api.facility_id), code: api.code, name: api.name, city: api.city,
        address: api.address || '', phone: api.phone || '', email: api.email || '',
        lat: api.lat, lng: api.lng, boundary: api.boundary,
        area_m2: api.measures.area_m2, perimeter_m: api.measures.perimeter_m,
        sides_m: api.measures.sides_m, plan_width_m: api.measures.width_m,
        plan_length_m: api.measures.length_m, is_sample: api.code === SAMPLE_CODE
    };
}

/** A warehouse the way the pages read it. */
function warehouseOf(api) {
    return {
        id: String(api.warehouse_id), facility_id: String(api.facility_id), number: api.number,
        code: api.code, name: api.name, height_m: api.height_m, boundary: api.boundary,
        area_m2: api.measures.area_m2, perimeter_m: api.measures.perimeter_m,
        sides_m: api.measures.sides_m, width_m: api.measures.width_m, length_m: api.measures.length_m
    };
}

export async function listFacilities() {
    return (await WmsService.listFacilities()).items.map(facilityOf);
}

/** Creates the facility or corrects it, with its data and its ground. */
export async function saveFacility(facility) {
    const body = {
        code: facility.code, name: facility.name, city: facility.city,
        address: facility.address || null, phone: facility.phone || null, email: facility.email || null,
        lat: facility.lat, lng: facility.lng, boundary: facility.boundary
    };
    const saved = facility.id ? await WmsService.updateFacility(facility.id, body)
        : await WmsService.createFacility(body);
    return facilityOf(saved);
}

export async function listWarehouses(facilityId) {
    return (await WmsService.listWarehouses(facilityId)).items.map(warehouseOf);
}

/**
 * Adds a warehouse to the facility's plan or changes it; every save is a
 * version of the plan on the service.
 */
export async function saveWarehouse(facilityId, warehouse, note) {
    const body = { name: warehouse.name, height_m: warehouse.height_m,
                   boundary: warehouse.boundary, note: note || null };
    const saved = warehouse.id ? await WmsService.updateWarehouse(warehouse.id, body)
        : await WmsService.createWarehouse(facilityId, body);
    return warehouseOf(saved);
}

export async function removeWarehouse(warehouseId) {
    return warehouseOf(await WmsService.removeWarehouse(warehouseId));
}

/** The inside of a warehouse, kept in this browser until its step. */
export async function warehouseLayout(warehouse) {
    const layout = read().layouts[warehouse.id] || { aisles: [], elements: [] };
    return clone({ warehouse, ...layout });
}

/** What a plan holds, as one list of items: the warehouses, or aisles and elements. */
function planItems(state, scopeId) {
    const layout = state.layouts[scopeId] || { aisles: [], elements: [] };
    return [...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
            ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))];
}

const POSITION = ['pos_x_m', 'pos_y_m'];
const SIZE = ['width_m', 'length_m', 'height_m', 'levels', 'boundary'];

/** One change per item, named by what moved most: its code, its place, its size. */
function diff(before, after, codeOf) {
    const changes = [];
    const old = new Map(before.map((item) => [item.id, item]));
    after.forEach((item) => {
        const previous = old.get(item.id);
        const entity = item.entity || 'WAREHOUSE';
        old.delete(item.id);
        if (!previous) {
            changes.push({ entity, entity_id: item.id, action: 'CREATE', before: null, after: item,
                           old_code: null, new_code: codeOf(item) });
            return;
        }
        const [oldCode, newCode] = [codeOf(previous), codeOf(item)];
        // By value: an outline is a list of points.
        const differs = (key) => JSON.stringify(previous[key]) !== JSON.stringify(item[key]);
        const moved = POSITION.some(differs);
        const resized = SIZE.some(differs);
        const touched = JSON.stringify(previous) !== JSON.stringify(item);
        const action = oldCode !== newCode ? 'RECODE' : moved ? 'MOVE' : resized ? 'RESIZE' : touched ? 'UPDATE' : null;
        if (action) {
            changes.push({ entity, entity_id: item.id, action, before: previous, after: item,
                           old_code: oldCode, new_code: newCode });
        }
    });
    old.forEach((item) => changes.push({ entity: item.entity || 'WAREHOUSE', entity_id: item.id,
        action: 'DELETE', before: item, after: null, old_code: codeOf(item), new_code: null }));
    return changes;
}

/**
 * Saves the inside of a warehouse and records it, in this browser: a full
 * copy (even for one small change) and each change one by one. Nothing is
 * recorded when nothing changed.
 *
 * @param {object} save
 * @param {string} save.scopeId - The warehouse.
 * @param {object[]} save.items - Aisles and elements (with `entity`).
 * @param {Function} save.codeOf - The code of an item, to record recodings.
 * @param {string} save.note - Why, in the user's words.
 * @param {string} save.user - Who.
 * @returns {Promise<object|null>} The version written, or null.
 */
export async function savePlan(save) {
    const state = read();
    const changes = diff(planItems(state, save.scopeId), save.items, save.codeOf);
    if (!changes.length) return null;
    const strip = ({ entity, ...item }) => item;
    state.layouts[save.scopeId] = {
        aisles: save.items.filter((one) => one.entity === 'AISLE').map(strip),
        elements: save.items.filter((one) => one.entity === 'ELEMENT').map(strip)
    };
    const previous = state.versions.filter((one) => one.scope_id === save.scopeId);
    const version = {
        id: newId(), scope: 'WAREHOUSE', scope_id: save.scopeId, version: previous.length + 1,
        snapshot: clone(save.items), note: save.note || '', created_by: save.user,
        created_at: new Date().toISOString(), changes
    };
    state.versions.push(version);
    write(state);
    return clone(version);
}

/**
 * The versions of a plan, the latest first: a facility's from the service,
 * a warehouse's from this browser.
 */
export async function versions(scope, scopeId) {
    if (scope === 'FACILITY') {
        return (await WmsService.layoutVersions(scopeId)).items.map((one) => ({
            id: String(one.version_id), version: one.number, note: one.note || '',
            created_by: one.created_by, created_at: one.created_at,
            changes: one.changes.map((change) => ({ ...change, entity_id: String(change.entity_id) })),
            snapshot: one.warehouses.map(warehouseOf)
        }));
    }
    return clone(read().versions.filter((one) => one.scope_id === scopeId)
        .sort((one, other) => other.version - one.version));
}

/**
 * The sample facility on the service, for the demo: created once with its
 * three warehouses; the first one gets a sample inside in this browser.
 *
 * @returns {Promise<boolean>} Whether it was created now (false: it was there).
 */
export async function createSample() {
    if ((await listFacilities()).some((one) => one.code === SAMPLE_CODE)) return false;
    const facility = await saveFacility({
        code: SAMPLE_CODE, name: 'Planta Central (ejemplo)', city: 'Cochabamba',
        address: 'Av. Ejemplo 1234', ...SAMPLE_PIN, boundary: fromPlane(SAMPLE_PIN, SAMPLE_OUTLINE_M)
    });
    const created = [];
    for (const sample of SAMPLE_WAREHOUSES) {
        created.push(await saveWarehouse(facility.id, {
            name: sample.name, height_m: sample.height_m, boundary: fromPlane(SAMPLE_PIN, sample.outline)
        }, 'Ejemplo'));
    }
    const state = read();
    state.layouts[created[0].id] = sampleWarehouseLayout(created[0].id);
    write(state);
    return true;
}
