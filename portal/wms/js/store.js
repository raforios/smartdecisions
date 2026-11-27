/**
 * The WMS data the pages read and write, all of it on the `wms` service
 * (`services/WmsService.js`), shaped here the way the pages read it: string
 * ids, measures at the top, and an element's kind by its code.
 *
 * Inside a warehouse the pages work on the warehouse's own plan, in metres;
 * each element carries the height of each of its levels.
 */
import { assignAisles } from './codes.js';
import { fromPlane } from './geo.js';
import { WmsService } from './services/WmsService.js';

/**
 * What the editor proposes when an element of a kind is added; each element
 * is then entered with its own measures. A kind of the client's own gets
 * the generic proposal.
 */
const PROPOSED = {
    RACK: { width_m: 6, length_m: 1.2, level_height_m: 1.5, levels: 4 },
    SHELF: { width_m: 3, length_m: 0.6, level_height_m: 0.45, levels: 5 },
    PALLET: { width_m: 1.2, length_m: 1, level_height_m: 1.5, levels: 1 },
    FLOOR: { width_m: 6, length_m: 4, level_height_m: 1.5, levels: 1 }
};
const GENERIC = { width_m: 2, length_m: 1, level_height_m: 1.5, levels: 1 };

const newId = () => (crypto.randomUUID ? crypto.randomUUID()
    : `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`);

/** The sample site: an irregular plot of about 130 × 90 m around its pin. */
const SAMPLE_PIN = { lat: -17.39, lng: -66.16 };
const SAMPLE_CODE = 'PLANTA-01';
const SAMPLE_OUTLINE_M = [{ x: -65, y: -45 }, { x: 60, y: -45 }, { x: 65, y: 10 },
                          { x: 40, y: 45 }, { x: -65, y: 45 }];
// Outlines in metres around the pin; the third one is not a rectangle.
const SAMPLE_WAREHOUSES = [
    { code: 'A1', name: 'Producto terminado', height_m: 9,
      outline: [{ x: -57, y: -37 }, { x: -1, y: -37 }, { x: -1, y: 5 }, { x: -57, y: 5 }] },
    { code: 'A2', name: 'Materia prima', height_m: 8,
      outline: [{ x: 7, y: -37 }, { x: 43, y: -37 }, { x: 43, y: -7 }, { x: 7, y: -7 }] },
    { code: 'A3', name: 'Despacho', height_m: 6,
      outline: [{ x: 7, y: 3 }, { x: 37, y: 3 }, { x: 37, y: 13 }, { x: 27, y: 21 }, { x: 7, y: 21 }] }
];

/** The sample inside of a 56 × 42 m warehouse: four aisles, racks on both sides, floor areas. */
function sampleWarehouseLayout() {
    const aisles = [];
    const elements = [];
    const rack = (x, y) => ({ id: newId(), type: 'RACK', pos_x_m: x, pos_y_m: y, width_m: 6,
                              length_m: 1.2, level_heights: [1.5, 1.5, 1.5, 1.5],
                              capacity_pallets: 2, capacity_weight_kg: 2000 });
    for (let index = 0; index < 4; index += 1) {
        const top = 4 + index * 7.4;
        aisles.push({ id: newId(), number: index + 1, name: `Pasillo ${index + 1}`,
                      pos_x_m: 4, pos_y_m: top + 1.2, width_m: 48, length_m: 3.5, bay_m: 6 });
        for (let slot = 0; slot < 8; slot += 1) {
            elements.push(rack(4 + slot * 6, top), rack(4 + slot * 6, top + 4.7));
        }
    }
    for (let slot = 0; slot < 5; slot += 1) {
        elements.push({ id: newId(), type: 'FLOOR', pos_x_m: 4 + slot * 8, pos_y_m: 35, width_m: 6,
                        length_m: 4, level_heights: [1.5], capacity_pallets: 12,
                        capacity_weight_kg: 12000 });
    }
    // Numbered as the editor numbers them: by aisle and bay.
    return { aisles, elements: assignAisles(elements.map((one) => ({ ...one, number: 0 })), aisles) };
}

/** A kind of element the way the pages read it, with what the editor proposes. */
function typeOf(api) {
    const proposed = PROPOSED[api.code] || GENERIC;
    return { ...api, default_size: { width_m: proposed.width_m, length_m: proposed.length_m },
             default_level_height_m: proposed.level_height_m,
             default_levels: api.has_levels ? proposed.levels : 1 };
}

export async function elementTypes() {
    return (await WmsService.elementTypes()).items.map(typeOf);
}

/**
 * How the client codes its locations: the prefix of its aisles and levels,
 * the separator, and whether it is locked (a warehouse in use).
 */
export const coding = () => WmsService.coding();
export const saveCoding = (body) => WmsService.saveCoding(body);

/** Adds a kind of element of the client's own, or changes one's name, letter or colour. */
export async function saveElementType(type) {
    if (type.element_type_id) {
        return WmsService.changeElementType(type.element_type_id,
                                            { name: type.name, code_letter: type.code_letter, color: type.color });
    }
    return WmsService.createElementType(type);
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
        id: String(api.warehouse_id), facility_id: String(api.facility_id), code: api.code, name: api.name, height_m: api.height_m, boundary: api.boundary,
        area_m2: api.measures.area_m2, perimeter_m: api.measures.perimeter_m,
        sides_m: api.measures.sides_m, width_m: api.measures.width_m, length_m: api.measures.length_m,
        in_use: api.status === 'IN_USE',
        vender_warehouse_id: api.vender_warehouse_id ?? null, vender_id: api.vender_id ?? null,
        vender_code: api.vender_code ?? null, vender_description: api.vender_description ?? null,
        sale: api.sale ?? null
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
    const body = { code: warehouse.code, name: warehouse.name, height_m: warehouse.height_m,
                   boundary: warehouse.boundary, note: note || null };
    const saved = warehouse.id ? await WmsService.updateWarehouse(warehouse.id, body)
        : await WmsService.createWarehouse(facilityId, body);
    return warehouseOf(saved);
}

export async function removeWarehouse(warehouseId) {
    return warehouseOf(await WmsService.removeWarehouse(warehouseId));
}

/** Puts a warehouse in use: from then on it is not deleted and every change is history. */
export async function putInUse(warehouseId) {
    return warehouseOf(await WmsService.setWarehouseStatus(warehouseId, 'IN_USE'));
}

/** Puts an empty warehouse back to being built; its movements go to the archive. */
export async function backToBuilding(warehouseId) {
    return warehouseOf(await WmsService.setWarehouseStatus(warehouseId, 'BUILDING'));
}

/** Deletes a facility with its warehouses, while none of them is in use. */
export async function deleteFacility(facilityId) {
    return WmsService.deleteFacility(facilityId);
}

// Aisles and elements come from different tables and may share a number:
// the pages key every item of a plan by its id, so each kind gets a prefix.
const aisleId = (id) => `a${id}`;
const elementId = (id) => `e${id}`;

/** An aisle the way the pages read it. */
function aisleOf(api) {
    return { id: aisleId(api.aisle_id), number: api.number, name: api.name || `Pasillo ${api.number}`,
             pos_x_m: api.pos_x_m, pos_y_m: api.pos_y_m, width_m: api.width_m,
             length_m: api.length_m, bay_m: api.bay_m, rotation_deg: api.rotation_deg || 0 };
}

/** An element the way the pages read it: its kind by code, the height of each level. */
function elementOf(api, types) {
    const first = api.locations[0] || {};
    const kind = types.find((one) => one.element_type_id === api.element_type_id) || {};
    return {
        id: elementId(api.element_id), type: kind.code, code: api.code,
        aisle_id: api.aisle_id === null ? null : aisleId(api.aisle_id), number: api.number,
        pos_x_m: api.pos_x_m, pos_y_m: api.pos_y_m, width_m: api.width_m, length_m: api.length_m,
        rotation_deg: api.rotation_deg || 0, height_m: api.height_m, level_heights: api.locations.map((one) => one.height_m),
        capacity_pallets: first.capacity_pallets ?? null,
        capacity_weight_kg: first.capacity_weight_kg ?? null, locations: api.locations
    };
}

/** A door or window the way the pages read it. */
function openingOf(api) {
    return { id: `o${api.opening_id}`, kind: api.kind, name: api.name || '', wall: api.wall,
             offset_m: api.offset_m, width_m: api.width_m, height_m: api.height_m, sill_m: api.sill_m };
}

/**
 * The inside of a warehouse on its own plan: the walls in metres, the
 * aisles (with their priority), the elements, and the doors and windows.
 */
export async function warehouseLayout(warehouse) {
    const [layout, types, coding] = await Promise.all([
        WmsService.warehouseLayout(warehouse.id), elementTypes(), WmsService.coding()]);
    return {
        coding,
        warehouse: { ...warehouse, width_m: layout.plan.width_m, length_m: layout.plan.length_m,
                     outline: layout.plan.outline },
        aisles: layout.aisles.map(aisleOf),
        elements: layout.elements.map((one) => elementOf(one, types)),
        openings: layout.openings.map(openingOf)
    };
}

/**
 * A proposed layout for an empty warehouse being built, as the editor's
 * items: nothing is saved until the user saves the plan.
 *
 * @param {string} warehouseId - The warehouse.
 * @param {object} draft - The kind of element, its measures and the room kept free.
 * @returns {Promise<object[]>} Aisles and elements, with `entity`.
 */
export async function proposeLayout(warehouseId, draft) {
    const [proposal, types] = await Promise.all([WmsService.proposeLayout(warehouseId, draft), elementTypes()]);
    const aisles = proposal.aisles.map((one) => ({
        id: one.key, entity: 'AISLE', number: one.number, name: `Pasillo ${one.number}`,
        pos_x_m: one.pos_x_m, pos_y_m: one.pos_y_m, width_m: one.width_m, length_m: one.length_m,
        bay_m: one.bay_m, rotation_deg: one.rotation_deg || 0 }));
    const elements = proposal.elements.map((one) => ({
        id: crypto.randomUUID(), entity: 'ELEMENT',
        type: types.find((kind) => kind.element_type_id === one.element_type_id).code,
        aisle_id: one.aisle_key, number: one.number, pos_x_m: one.pos_x_m, pos_y_m: one.pos_y_m,
        width_m: one.width_m, length_m: one.length_m, rotation_deg: one.rotation_deg || 0,
        level_heights: one.levels.map((level) => level.height_m),
        capacity_pallets: one.levels[0]?.capacity_pallets ?? null,
        capacity_weight_kg: one.levels[0]?.capacity_weight_kg ?? null }));
    return [...aisles, ...elements];
}

/** The id the service gave an element, or null for one made in the browser. */
const storedId = (id) => {
    const match = /^e(\d+)$/.exec(String(id));
    return match ? Number(match[1]) : null;
};

/** An aisle's key for the service: its id for one it gave (`a12` → `12`), else the browser's. */
const aisleKey = (id) => {
    const match = /^a(\d+)$/.exec(String(id));
    return match ? match[1] : String(id);
};

/** The body of a layout save: the whole inside, as the service receives it. */
function layoutBody(items, types, note, openings = []) {
    const aisles = items.filter((one) => one.entity === 'AISLE');
    const elements = items.filter((one) => one.entity === 'ELEMENT');
    return {
        note: note || null,
        aisles: aisles.map((one) => ({ key: aisleKey(one.id), number: one.number, name: one.name || null,
                                       pos_x_m: one.pos_x_m, pos_y_m: one.pos_y_m, width_m: one.width_m,
                                       length_m: one.length_m, bay_m: one.bay_m,
                                       rotation_deg: one.rotation_deg || 0 })),
        elements: elements.map((one) => ({
            element_id: storedId(one.id),
            element_type_id: types.find((type) => type.code === one.type).element_type_id,
            aisle_key: one.aisle_id ? aisleKey(one.aisle_id) : null, number: one.number,
            pos_x_m: one.pos_x_m, pos_y_m: one.pos_y_m, width_m: one.width_m, length_m: one.length_m,
            rotation_deg: one.rotation_deg || 0,
            levels: one.level_heights.map((height) => ({
                height_m: height, capacity_pallets: one.capacity_pallets ?? null,
                capacity_weight_kg: one.capacity_weight_kg ?? null
            }))
        })),
        openings: openings.map((one) => ({
            opening_id: /^o\d+$/.test(one.id) ? Number(one.id.slice(1)) : null, kind: one.kind,
            name: one.name || null, wall: one.wall, offset_m: one.offset_m, width_m: one.width_m,
            height_m: one.height_m, sill_m: one.kind === 'WINDOW' ? one.sill_m : null
        }))
    };
}

/**
 * Saves the whole inside of a warehouse on the service; it writes a version
 * when something changed.
 *
 * @param {object} save
 * @param {string} save.scopeId - The warehouse.
 * @param {object[]} save.items - Aisles and elements (with `entity`).
 * @param {object[]} save.openings - Doors and windows: those left out are removed.
 * @param {string} save.note - Why, in the user's words.
 * @returns {Promise<number|null>} The number of the version written, or null.
 */
export async function savePlan(save) {
    const types = await elementTypes();
    const before = (await WmsService.warehouseLayoutVersions(save.scopeId)).items[0];
    await WmsService.saveWarehouseLayout(save.scopeId, layoutBody(save.items, types, save.note, save.openings));
    const after = (await WmsService.warehouseLayoutVersions(save.scopeId)).items[0];
    return after && after.number !== before?.number ? after.number : null;
}

/** One change as the history page reads it. */
const changeOf = (change) => ({ ...change, entity_id: String(change.entity_id) });

/**
 * The versions of a plan, the latest first: a facility's (its warehouses)
 * or a warehouse's (its aisles and elements).
 */
export async function versions(scope, scopeId) {
    if (scope === 'FACILITY') {
        return (await WmsService.layoutVersions(scopeId)).items.map((one) => ({
            id: String(one.version_id), version: one.number, note: one.note || '',
            created_by: one.created_by, created_at: one.created_at,
            changes: one.changes.map(changeOf), snapshot: one.warehouses.map(warehouseOf)
        }));
    }
    const [list, types] = await Promise.all([WmsService.warehouseLayoutVersions(scopeId), elementTypes()]);
    return list.items.map((one) => ({
        id: String(one.version_id), version: one.number, note: one.note || '',
        created_by: one.created_by, created_at: one.created_at, changes: one.changes.map(changeOf),
        snapshot: [...one.aisles.map((aisle) => ({ ...aisleOf(aisle), entity: 'AISLE' })),
                   ...one.elements.map((element) => ({ ...elementOf(element, types), entity: 'ELEMENT' }))]
    }));
}

/**
 * The sample facility on the service, for the demo: created once with its
 * three warehouses, the first one with its inside.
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
            code: sample.code, name: sample.name, height_m: sample.height_m,
            boundary: fromPlane(SAMPLE_PIN, sample.outline)
        }, 'Ejemplo'));
    }
    const inside = sampleWarehouseLayout();
    const items = [...inside.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                   ...inside.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))];
    await WmsService.saveWarehouseLayout(created[0].id, layoutBody(items, await elementTypes(), 'Ejemplo'));
    return true;
}
