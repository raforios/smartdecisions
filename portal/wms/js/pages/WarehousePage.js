/**
 * A warehouse's layout: its aisles and its elements (racks, shelves,
 * pallets, floor zones), dragged into place on the warehouse's own plan.
 *
 * An element belongs to the aisle it stands beside and is numbered by its
 * order along it, so moving one can change its code and the codes of the
 * ones it passes. Before that happens the page lists every code that changes
 * and waits for the user to confirm.
 *
 * The doors and windows sit on the walls and slide along them. The loading
 * doors give each aisle its priority (1 for the nearest); while the
 * warehouse is being built its aisles can be numbered by it.
 */
import {
    aislePart, assignAisles, DEFAULT_BAY_M, elementCode, levelPart, locationCodes, planLabel, runsAcross
} from '../codes.js';
import { corners, liesWithin } from '../geo.js';
import { freeSpot, overlaps, PlanEditor } from '../plan.js';
import { aislePriorities, freeOffset, OPENING_KINDS, openingProblem } from '../planOpenings.js';
import { attachPlan3D } from '../planSwitch.js';
import { WmsService, errorText } from '../services/WmsService.js';
import { bindKind, openingFrom, openingPanelMarkup, openingToolMarkup } from './openingsPanel.js';
import { bindGeneratorKind, draftFrom, generatorMarkup } from './generatorPanel.js';
import {
    elementTypes, listFacilities, listWarehouses, proposeLayout, savePlan, warehouseLayout
} from '../store.js';
import {
    escapeHtml, guardLeave, metres, notify, numberOf, pendingCount, saveBar, selection
} from '../ui.js';

const clone = (value) => JSON.parse(JSON.stringify(value));
const SHOWN_CHANGES = 12;
const MAX_LEVELS = 12;
/** An angle between -180 and 180 degrees. */
const normalAngle = (angle) => ((((angle + 180) % 360) + 360) % 360) - 180;
/** The turn field of an element or aisle panel. */
const turnField = (item) => `<label class="field"><span>Giro (°)</span><input type="number" name="rotation_deg"
    step="0.5" min="-180" max="180" value="${Math.round((item.rotation_deg || 0) * 10) / 10}"></label>`;
const totalHeight = (item) => item.level_heights.reduce((sum, height) => sum + height, 0);
/**
 * An aisle on the plan: its part of the code, with the client's prefix, and
 * its name when the warehouse calls it something else («Galletas», «Saldos»).
 */
export const aisleLabel = (aisle, coding) => (aisle.name && aisle.name !== `Pasillo ${aisle.number}`
    ? `${aislePart(coding, aisle)} · ${aisle.name}` : aislePart(coding, aisle));
/** The aisle's fill: diagonal stripes, the floor marking of a real aisle. */
const AISLE_STRIPES = '<pattern id="aisleStripes" width="1" height="1" patternUnits="userSpaceOnUse" ' +
    'patternTransform="rotate(45)"><rect width="1" height="1" fill="var(--plan-aisle)"></rect>' +
    '<line x1="0" y1="0" x2="0" y2="1" stroke="var(--plan-aisle-stripe)" stroke-width="0.35"></line></pattern>';

export async function mountWarehouse(host, { go, view }) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => one.id === selection.facility) || facilities[0];
    const warehouses = facility ? await listWarehouses(facility.id) : [];
    const current = warehouses.find((one) => one.id === selection.warehouse) || warehouses[0];
    if (!current) {
        host.innerHTML = '<div class="card"><p>Esta instalación todavía no tiene almacenes: agrégalos en su plano.</p></div>';
        return;
    }
    selection.warehouse = current.id;
    const types = await elementTypes();
    const layout = await warehouseLayout(current);
    const warehouse = layout.warehouse;
    const tag = (entity) => (item) => ({ ...item, entity });
    let saved = [...layout.aisles.map(tag('AISLE')), ...layout.elements.map(tag('ELEMENT'))];
    let draft = clone(saved);
    let savedOpenings = layout.openings;
    let openings = clone(savedOpenings);
    let priorities = new Map();
    // What is not saved yet: aisles and elements, and the doors and windows.
    const unsaved = () => pendingCount(saved, draft) + pendingCount(savedOpenings, openings);
    const aislesOf = (items) => items.filter((one) => one.entity === 'AISLE');
    const elementsOf = (items) => items.filter((one) => one.entity === 'ELEMENT');
    const typeOf = (element) => types.find((one) => one.code === element.type);
    const coding = layout.coding;
    const codeOf = (item, items = draft) => (item.entity === 'AISLE' ? aislePart(coding, item)
        : elementCode(warehouse, aislesOf(items), types, item, coding));

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>${escapeHtml(warehouse.code)} · ${escapeHtml(warehouse.name)}
                ${warehouse.in_use ? '<span class="badge badge-info">en uso</span>' : '<span class="badge badge-warn">en construcción</span>'}</h1>
            ${current.sale === false ? '<p class="sale-band">Almacén sin venta: de él no salen pedidos de VENDER.</p>' : ''}
            <p>${escapeHtml(facility.name)} · plano de ${metres(warehouse.width_m)} × ${metres(warehouse.length_m)}
               a lo largo de su pared más larga, ${metres(warehouse.height_m)} de alto. Replica el almacén como está:
               cada elemento toma el pasillo que tiene al lado y el número del módulo donde está, impares de un
               lado y pares del otro.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <div id="saveBarHost"></div>
        <div class="plan-layout">
            <section class="card plan-card">
                <div class="plan-tools">
                    ${warehouse.in_use ? '' : generatorMarkup(types)}
                    <form id="addElement" class="tool-group" novalidate>
                        <p class="tool-title">Nuevo elemento</p>
                        <label class="field"><span>Tipo</span>
                            <select name="type">${types.map((one) => `<option value="${one.code}">${escapeHtml(one.name)}</option>`).join('')}</select></label>
                        <label class="field"><span>Ancho (m)</span><input type="number" name="width_m" step="0.1" min="0.5" required></label>
                        <label class="field"><span>Fondo (m)</span><input type="number" name="length_m" step="0.1" min="0.5" required></label>
                        <label class="field" data-levels><span>Niveles</span><input type="number" name="levels" min="1" max="${MAX_LEVELS}"></label>
                        <label class="field"><span id="levelHeightLabel">Alto por nivel (m)</span><input type="number" name="level_height" step="0.05" min="0.1" required></label>
                        <label class="field"><span id="palletsLabel">Palets por nivel</span><input type="number" name="capacity_pallets" min="0"></label>
                        <label class="field"><span>Peso máx. (kg)</span><input type="number" name="capacity_weight_kg" min="0"></label>
                        <button type="submit" class="btn btn-primary" data-btn-icon="plus">Agregar elemento</button>
                    </form>
                    <form id="addAisle" class="tool-group" novalidate>
                        <p class="tool-title">Nuevo pasillo</p>
                        <label class="field"><span>Nombre</span><input name="name" maxlength="40" placeholder="Galletas, Saldos…"></label>
                        <label class="field"><span>Módulo (m)</span><input type="number" name="bay_m" step="0.1" min="0.5" value="${DEFAULT_BAY_M}" required></label>
                        <button type="submit" class="btn btn-secondary" data-btn-icon="plus">Dibujar pasillo</button>
                        <p class="muted small" id="drawHint">Presiona donde empieza el pasillo y arrastra a lo largo de él; suelta,
                           abre el ancho moviendo el mouse y haz clic. Esc cancela.</p>
                    </form>
                    ${openingToolMarkup(warehouse.outline)}
                </div>
                <div class="plan-legend">${types.map((one) => `<span><i style="background:${one.color}"></i>${escapeHtml(one.name)}</span>`).join('')}
                    <span><i class="is-aisle"></i>Pasillo</span>
                    <span><i class="is-loading-door"></i>${OPENING_KINDS.LOADING_DOOR}</span>
                    <span><i class="is-staff-door"></i>${OPENING_KINDS.STAFF_DOOR}</span>
                    <span><i class="is-window"></i>${OPENING_KINDS.WINDOW}</span></div>
                <div class="plan-host" id="planHost"></div>
            </section>
            <aside class="card plan-panel" id="planPanel"></aside>
        </div>`;

    const panel = host.querySelector('#planPanel');
    let pending = null;
    const refreshBar = saveBar(host.querySelector('#saveBarHost'), {
        onSave: async (note) => {
            // The service refuses it too: a piece on another or out of the walls.
            if (draft.some(clashes)) {
                notify('Hay elementos encima de otros o fuera de las paredes (en rojo): muévelos antes de guardar.', 'error');
                return;
            }
            let version;
            try {
                version = await savePlan({ scopeId: warehouse.id, items: draft, openings, note });
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: el layout no se guardó.'), 'error');
                return;
            }
            notify(version ? `Versión ${version} del layout guardada.` : 'No había cambios.', 'success');
            // Read again: the service gives the new aisles and elements their ids.
            saved = draft;
            savedOpenings = openings;
            await mountWarehouse(host, { go, view });
        },
        onDiscard: () => {
            draft = clone(saved);
            openings = clone(savedOpenings);
            pending = null;
            editor.select(null);
            refresh();
        }
    });
    guardLeave(view, () => unsaved() > 0);

    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, fits: (item) => insideWalls(item), rotatable: () => true,
        wallNumbers: true,
        onOpeningSelect: (opening) => paintOpening(opening),
        onOpeningDrop: (opening, offset) => changeOpening({ ...opening, offset_m: offset }),
        onRotate: (item, angle) => propose(draft.map((one) => (one.id === item.id
            ? { ...one, rotation_deg: angle } : one)), 'Girar'),
        look: (item) => {
            if (item.entity === 'AISLE') {
                const priority = priorities.get(item.id);
                // Short on the plan, where a narrow aisle has no room; whole in its tooltip.
                return { kind: 'aisle', fill: 'url(#aisleStripes)', stroke: 'var(--plan-aisle-line)',
                         label: aisleLabel(item, coding), sub: priority ? `${priority}.º` : '',
                         title: `${item.name} · ${metres(item.width_m)} × ${metres(item.length_m)}${priority
                             ? ` · prioridad ${priority} de ${priorities.size}` : ''}` };
            }
            const type = typeOf(item);
            const code = codeOf(item);
            return { kind: 'element', fill: type.color,
                     stroke: clashes(item) ? 'var(--danger)' : 'var(--plan-element-line)',
                     label: planLabel(warehouse, coding, code),
                     title: `${code} · ${type.name}${type.has_levels ? ` · ${item.level_heights.length} niveles` : ''}` };
        },
        onSelect: (item) => paint(item),
        onDrop: (item, x, y) => propose(draft.map((one) => (one.id === item.id ? { ...one, pos_x_m: x, pos_y_m: y } : one)),
                                        'Mover'),
        onBlocked: () => notify('Ahí ya hay otro elemento o un pasillo: volvió a su lugar.', 'error'),
        onOpen: () => {},
        defs: AISLE_STRIPES
    });

    // The same warehouse in 3D; it reads the stock the first time it opens.
    const views = attachPlan3D({ editor, warehouse, typeOf, stock: () => WmsService.warehouseStock(current.id) });

    /** Whether a rectangle stands within the warehouse's walls. */
    function insideWalls(item) {
        return liesWithin(corners(item), warehouse.outline);
    }

    /** Whether a rectangle stands on another one or out of the walls: not saved so. */
    function clashes(item) {
        return !insideWalls(item) || draft.some((other) => other.id !== item.id && overlaps(item, other));
    }

    /** Numbers the elements of a new arrangement by their aisles. */
    function arrange(items) {
        const aisles = aislesOf(items);
        return [...aisles, ...assignAisles(elementsOf(items), aisles).map((one) => ({ ...one, entity: 'ELEMENT' }))];
    }

    /**
     * Applies a new arrangement, or first shows the codes it changes. A new
     * element has no old code: only the existing ones count as changes.
     */
    function propose(next, what) {
        const arranged = arrange(next);
        const before = new Map(elementsOf(draft).map((one) => [one.id, codeOf(one)]));
        const changes = elementsOf(arranged)
            .filter((one) => before.has(one.id))
            .map((one) => ({ id: one.id, from: before.get(one.id), to: codeOf(one, arranged) }))
            .filter((change) => change.from !== change.to);
        if (!changes.length) {
            commit(arranged);
            return;
        }
        pending = { arranged, changes, what };
        paint(draft.find((one) => one.id === editor.selectedId) || null);
    }

    function commit(arranged) {
        draft = arranged;
        pending = null;
        refresh();
    }

    function refresh() {
        priorities = aislePriorities(aislesOf(draft), openings, warehouse.outline);
        editor.openings = openings;
        editor.setItems(draft);
        paintSelected();
        refreshBar(unsaved());
        // Pending changes keep the user here; the selector would drop them.
        host.querySelector('#warehousePick').disabled = unsaved() > 0;
    }

    /** The panel of what is selected: a door or window, an aisle or element, or nothing. */
    function paintSelected() {
        const opening = openings.find((one) => one.id === editor.selectedId);
        if (opening && !pending) {
            paintOpening(opening);
            return;
        }
        paint(draft.find((one) => one.id === editor.selectedId) || null);
    }

    const OPENING_PROBLEMS = {
        OPENING_OFF_WALL: 'Con esas medidas se sale de su pared.',
        OPENINGS_OVERLAP: 'Pisa otra puerta o ventana de la misma pared.'
    };

    /** Applies a door or window that still fits its wall; else says why and leaves it. */
    function changeOpening(candidate) {
        const problem = openingProblem(candidate, openings, warehouse.outline);
        if (problem) {
            notify(OPENING_PROBLEMS[problem], 'error');
            paintSelected();
            return;
        }
        openings = openings.map((one) => (one.id === candidate.id ? candidate : one));
        refresh();
    }

    function paintOpening(opening) {
        panel.innerHTML = openingPanelMarkup(opening, warehouse.outline);
        const form = panel.querySelector('#openingForm');
        bindKind(form, false);
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            changeOpening(openingFrom(form, opening));
        });
        panel.querySelector('#removeOpening').addEventListener('click', () => {
            editor.selectedId = null;
            openings = openings.filter((one) => one.id !== opening.id);
            refresh();
        });
    }

    /**
     * Numbers the aisles by their priority: P1 the nearest to a loading door.
     * Only while the warehouse is being built: its labels are printed once
     * the layout is done. An aisle still called by its number takes the new one.
     */
    function renumberMarkup() {
        if (warehouse.in_use || !priorities.size) return '';
        return `<div class="labels-tool">
                <p class="panel-label">Pasillos por cercanía a las puertas de carga</p>
                <p class="muted small">Numera los pasillos según su prioridad: el más cercano a una puerta de carga es el 1.</p>
                <button type="button" class="btn btn-secondary btn-small" data-btn-icon="refresh" id="renumber">Numerar por cercanía</button>
            </div>`;
    }

    function renumber() {
        const next = draft.map((one) => {
            if (one.entity !== 'AISLE') return one;
            const number = priorities.get(one.id);
            const named = one.name && one.name !== `Pasillo ${one.number}`;
            return { ...one, number, name: named ? one.name : `Pasillo ${number}` };
        });
        propose(next, 'Numerar por cercanía');
    }

    function confirmMarkup() {
        const shown = pending.changes.slice(0, SHOWN_CHANGES);
        const more = pending.changes.length - shown.length;
        return `
            <div class="recode-confirm" role="alertdialog" aria-labelledby="recodeTitle">
                <h3 id="recodeTitle">${escapeHtml(pending.what)}: cambian ${pending.changes.length} código${pending.changes.length === 1 ? '' : 's'}</h3>
                <p class="muted small">Las etiquetas impresas siguen llevando a su lugar; conviene reimprimirlas.</p>
                <ul class="recode-list">${shown.map((change) => `
                    <li><span class="code">${escapeHtml(change.from)}</span> → <span class="code is-new">${escapeHtml(change.to)}</span></li>`).join('')}
                    ${more > 0 ? `<li class="muted">y ${more} más</li>` : ''}</ul>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="recodeCancel">Cancelar</button>
                    <button type="button" class="btn btn-save btn-small" data-btn-icon="check" id="recodeOk">Confirmar</button>
                </div>
            </div>`;
    }

    /** Printing the labels of the whole warehouse, an element or an aisle, in one of the three formats. */
    function labelsMarkup(what) {
        return `<div class="labels-tool">
                <p class="panel-label">Etiquetas ${what}</p>
                <div class="field-row">
                    <label class="field"><span>Formato</span><select name="label_format" data-labels-format>
                        <option value="THERMAL">Térmica 100 × 50 mm</option>
                        <option value="SHEET">Hoja A4, 14 por hoja</option>
                        <option value="SIGN">Señalética A3</option>
                    </select></label>
                </div>
                <button type="button" class="btn btn-secondary btn-small" data-btn-icon="print" data-labels-print>Imprimir etiquetas</button>
            </div>`;
    }

    function bindLabels(scope) {
        const button = panel.querySelector('[data-labels-print]');
        if (!button) return;
        button.addEventListener('click', async () => {
            if (unsaved()) {
                notify('Guarda el layout antes de imprimir: las etiquetas salen con los códigos guardados.', 'error');
                return;
            }
            // Opened on the click itself: a window opened after waiting for the service is blocked.
            const tab = window.open('', '_blank');
            try {
                const printed = await WmsService.printLabels(warehouse.id, {
                    label_format: panel.querySelector('[data-labels-format]').value, ...scope,
                    note: current.sale === true ? 'Para venta' : current.sale === false ? 'No es para venta' : null });
                tab.location = await WmsService.fileUrl(printed.file_key);
                notify(`${printed.labels} etiqueta${printed.labels === 1 ? '' : 's'} lista${printed.labels === 1 ? '' : 's'} para imprimir.`, 'success');
            } catch (error) {
                if (tab) tab.close();
                notify(errorText(error, 'El servicio no respondió: las etiquetas no se generaron.'), 'error');
            }
        });
    }

    // The service's id of a saved aisle or element ('a12', 'e34'); none for one not saved yet.
    const savedId = (item) => (/^[ae]\d+$/.test(item.id) ? Number(item.id.slice(1)) : null);

    function elementPanel(item) {
        const type = typeOf(item);
        const codes = locationCodes(warehouse, aislesOf(draft), types, item, coding);
        return `
            <form id="itemForm" class="panel-form" novalidate>
                <h3>${escapeHtml(codeOf(item))} <span class="badge badge-info">${escapeHtml(type.name)}</span></h3>
                <div class="field-row">
                    ${type.has_levels ? `<label class="field"><span>Niveles</span><input type="number" name="levels" min="1" max="${MAX_LEVELS}" value="${item.level_heights.length}"></label>` : ''}
                    <label class="field"><span>Ancho (m)</span><input type="number" name="width_m" step="0.1" min="0.5" value="${item.width_m}"></label>
                    <label class="field"><span>Fondo (m)</span><input type="number" name="length_m" step="0.1" min="0.5" value="${item.length_m}"></label>
                    ${turnField(item)}
                </div>
                <p class="panel-label">${type.has_levels ? 'Alto de cada nivel (m), desde el piso' : 'Alto (m)'}</p>
                <div class="field-row">${item.level_heights.map((height, index) => `
                    <label class="field"><span>${type.has_levels ? levelPart(coding, index + 1) : 'Alto'}</span>
                        <input type="number" name="level_${index}" step="0.05" min="0.1" value="${height}"></label>`).join('')}
                </div>
                <p class="muted small">Alto total: ${metres(Math.round(totalHeight(item) * 100) / 100)}.</p>
                <div class="field-row">
                    <label class="field"><span>Palets por ${type.has_levels ? 'nivel' : 'ubicación'}</span><input type="number" name="capacity_pallets" min="0" value="${item.capacity_pallets ?? ''}"></label>
                    <label class="field"><span>Peso máx. (kg)</span><input type="number" name="capacity_weight_kg" min="0" value="${item.capacity_weight_kg ?? ''}"></label>
                </div>
                <div class="form-actions">
                    <button type="submit" class="btn btn-secondary btn-small" data-btn-icon="check">Aplicar</button>
                    <button type="button" class="btn btn-ghost btn-small" data-btn-icon="refresh" id="rotate">Girar 90°</button>
                    <button type="button" class="btn btn-delete btn-small" data-btn-icon="trash" id="removeItem">Quitar</button>
                </div>
                <p class="panel-label">Ubicaciones (${codes.length})</p>
                <div class="code-chips">${codes.map((code) => `<span class="code">${escapeHtml(code)}</span>`).join('')}</div>
            </form>
            ${savedId(item) ? labelsMarkup('de este elemento') : ''}`;
    }

    function aislePanel(item) {
        const priority = priorities.get(item.id);
        return `
            <form id="itemForm" class="panel-form" novalidate>
                <h3>${escapeHtml(aisleLabel(item, coding))}
                    ${priority ? `<span class="badge badge-info">Prioridad ${priority} de ${priorities.size}</span>` : ''}</h3>
                <div class="field-row">
                    <label class="field"><span>Número</span><input type="number" name="number" min="1" value="${item.number}"></label>
                    <label class="field"><span>Nombre</span><input name="name" value="${escapeHtml(item.name)}"></label>
                </div>
                <div class="field-row">
                    <label class="field"><span>Largo (m)</span><input type="number" name="span" step="0.1" min="0.5" value="${runsAcross(item) ? item.width_m : item.length_m}"></label>
                    <label class="field"><span>Ancho (m)</span><input type="number" name="breadth" step="0.1" min="0.5" value="${runsAcross(item) ? item.length_m : item.width_m}"></label>
                    <label class="field"><span>Módulo (m)</span><input type="number" name="bay_m" step="0.1" min="0.5" value="${item.bay_m || DEFAULT_BAY_M}"></label>
                    ${turnField(item)}
                </div>
                <p class="muted small">Cada módulo es una posición a lo largo del pasillo: impares de un lado, pares del
                   otro. Un lado con puertas o cruces simplemente salta números. Mover un elemento sólo cambia su código.</p>
                <div class="form-actions">
                    <button type="submit" class="btn btn-secondary btn-small" data-btn-icon="check">Aplicar</button>
                    <button type="button" class="btn btn-ghost btn-small" data-btn-icon="refresh" id="rotate">Girar 90°</button>
                    <button type="button" class="btn btn-delete btn-small" data-btn-icon="trash" id="removeItem">Quitar</button>
                </div>
            </form>
            ${savedId(item) ? labelsMarkup('de este pasillo') : ''}`;
    }

    /** A change of size or position that still fits: within the walls, on nobody. */
    function fits(candidate) {
        return insideWalls(candidate) &&
            !draft.some((other) => other.id !== candidate.id && overlaps(candidate, other));
    }

    function paint(item) {
        if (pending) {
            panel.innerHTML = confirmMarkup();
            panel.querySelector('#recodeOk').addEventListener('click', () => commit(pending.arranged));
            panel.querySelector('#recodeCancel').addEventListener('click', () => {
                pending = null;
                refresh();
            });
            return;
        }
        if (!item) {
            panel.innerHTML = `<p class="muted">Selecciona un pasillo, un elemento, una puerta o una ventana para ver y
                corregir sus datos. Arrástralo para moverlo, o usa las flechas del teclado.</p>
                ${renumberMarkup()}${labelsMarkup('de todo el almacén')}`;
            bindLabels({});
            panel.querySelector('#renumber')?.addEventListener('click', renumber);
            return;
        }
        panel.innerHTML = item.entity === 'AISLE' ? aislePanel(item) : elementPanel(item);
        if (savedId(item)) bindLabels(item.entity === 'AISLE' ? { aisle_id: savedId(item) } : { element_ids: [savedId(item)] });
        const form = panel.querySelector('#itemForm');
        const change = (changes, what) => {
            const candidate = { ...item, ...changes };
            if (!fits(candidate)) {
                notify('Con esas medidas se sale de las paredes del almacén o pisa otro elemento.', 'error');
                return;
            }
            propose(draft.map((one) => (one.id === item.id ? candidate : one)), what);
        };
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            if (item.entity === 'AISLE') {
                const number = numberOf(form, 'number', item.number);
                if (aislesOf(draft).some((one) => one.id !== item.id && one.number === number)) {
                    notify(`Ya hay un pasillo ${number}.`, 'error');
                    return;
                }
                const span = numberOf(form, 'span', item.width_m);
                const breadth = numberOf(form, 'breadth', item.length_m);
                change({ number, name: form.elements.name.value.trim() || `Pasillo ${number}`,
                         bay_m: numberOf(form, 'bay_m', item.bay_m || DEFAULT_BAY_M),
                     rotation_deg: normalAngle(numberOf(form, 'rotation_deg', item.rotation_deg || 0)),
                         ...(runsAcross(item) ? { width_m: span, length_m: breadth } : { width_m: breadth, length_m: span }) },
                       'Corregir el pasillo');
                return;
            }
            // Each level keeps the height typed for it; new levels repeat the top one.
            const heights = item.level_heights.map((height, index) => numberOf(form, `level_${index}`, height));
            const count = form.elements.levels
                ? Math.min(Math.max(numberOf(form, 'levels', heights.length), 1), MAX_LEVELS) : 1;
            const levelHeights = Array.from({ length: count }, (_, index) => heights[index] ?? heights[heights.length - 1]);
            change({ level_heights: levelHeights,
                     width_m: numberOf(form, 'width_m', item.width_m), length_m: numberOf(form, 'length_m', item.length_m),
                     rotation_deg: normalAngle(numberOf(form, 'rotation_deg', item.rotation_deg || 0)),
                     capacity_pallets: numberOf(form, 'capacity_pallets', null),
                     capacity_weight_kg: numberOf(form, 'capacity_weight_kg', null) }, 'Corregir el elemento');
        });
        panel.querySelector('#rotate').addEventListener('click', () =>
            change({ rotation_deg: normalAngle((item.rotation_deg || 0) + 90) }, 'Girar'));
        panel.querySelector('#removeItem').addEventListener('click', () => {
            editor.selectedId = null;
            propose(draft.filter((one) => one.id !== item.id), 'Quitar');
        });
    }

    /**
     * Adds a rectangle in the middle of the plan if it is free, else in the
     * first free spot. With no free spot it still goes in the middle, in red:
     * the user moves it where it fits, and only then the version is saved.
     */
    function place(item) {
        const half = (room) => Math.max(0, Math.round(room)) / 2;
        const centre = { ...item, pos_x_m: half(warehouse.width_m - item.width_m),
                         pos_y_m: half(warehouse.length_m - item.length_m) };
        const spot = draft.some((other) => overlaps(centre, other)) || !insideWalls(centre)
            ? freeSpot(item, draft, warehouse.width_m, warehouse.length_m, insideWalls)
            : { x: centre.pos_x_m, y: centre.pos_y_m };
        if (!spot) notify('No hay un hueco libre de ese tamaño: quedó en el centro, en rojo; muévelo a su lugar.', 'info');
        editor.selectedId = item.id;
        const where = spot || { x: centre.pos_x_m, y: centre.pos_y_m };
        propose([...draft, { ...item, pos_x_m: where.x, pos_y_m: where.y }], 'Agregar');
    }

    // Each element is entered with its own measures: the type only proposes them.
    const elementForm = host.querySelector('#addElement');
    const suggest = () => {
        const type = types.find((one) => one.code === elementForm.elements.type.value);
        Object.entries({ ...type.default_size, levels: type.default_levels,
                         level_height: type.default_level_height_m,
                         capacity_pallets: type.has_levels ? 2 : 1 }).forEach(([key, value]) => {
            elementForm.elements[key].value = value;
        });
        elementForm.elements.capacity_weight_kg.value = '';
        elementForm.querySelector('[data-levels]').hidden = !type.has_levels;
        host.querySelector('#palletsLabel').textContent = type.has_levels ? 'Palets por nivel' : 'Palets';
        host.querySelector('#levelHeightLabel').textContent = type.has_levels ? 'Alto por nivel (m)' : 'Alto (m)';
    };
    elementForm.elements.type.addEventListener('change', suggest);
    suggest();
    elementForm.addEventListener('submit', (event) => {
        event.preventDefault();
        if (!elementForm.reportValidity()) return;
        const type = types.find((one) => one.code === elementForm.elements.type.value);
        const levels = type.has_levels
            ? Math.min(Math.max(numberOf(elementForm, 'levels', type.default_levels), 1), MAX_LEVELS) : 1;
        const levelHeight = numberOf(elementForm, 'level_height', type.default_level_height_m);
        place({ id: crypto.randomUUID(), entity: 'ELEMENT', type: type.code,
                width_m: numberOf(elementForm, 'width_m', type.default_size.width_m),
                length_m: numberOf(elementForm, 'length_m', type.default_size.length_m),
                level_heights: Array.from({ length: levels }, () => levelHeight),
                capacity_pallets: numberOf(elementForm, 'capacity_pallets', null),
                capacity_weight_kg: numberOf(elementForm, 'capacity_weight_kg', null), number: 0, aisle_id: null });
    });
    host.querySelector('#addAisle').addEventListener('submit', (event) => {
        event.preventDefault();
        const form = event.currentTarget;
        if (!form.reportValidity()) return;
        // The aisle is drawn on the plan: its length, width and turn come from the mouse.
        views.show('2D');
        notify('Dibuja el pasillo en el plano: presiona donde empieza y arrastra a lo largo de él.', 'info');
        editor.startDrawing((shape) => {
            const number = Math.max(0, ...aislesOf(draft).map((one) => one.number)) + 1;
            const aisle = { id: crypto.randomUUID(), entity: 'AISLE', number,
                            name: form.elements.name.value.trim() || `Pasillo ${number}`,
                            bay_m: numberOf(form, 'bay_m', DEFAULT_BAY_M), ...shape };
            if (!fits(aisle)) {
                notify('Ese pasillo se sale de las paredes o pisa un elemento: dibújalo de nuevo.', 'error');
                return;
            }
            form.elements.name.value = '';
            editor.selectedId = aisle.id;
            propose([...draft, aisle], 'Agregar');
        });
    });
    // The base layout: only for a warehouse being built, and only on request.
    const generator = host.querySelector('#generateLayout');
    /** Asks for the proposal and puts it in the plan, in place of every aisle and element. */
    async function generate() {
        let items;
        try {
            items = await proposeLayout(warehouse.id, draftFrom(generator, types));
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: no se generó la propuesta.'), 'error');
            paintSelected();
            return;
        }
        const aisles = items.filter((one) => one.entity === 'AISLE').length;
        editor.selectedId = null;
        views.show('2D');
        commit(arrange(items));
        notify(`Propuesta lista: ${aisles} pasillo${aisles === 1 ? '' : 's'} y ${items.length - aisles} elementos.
            Ajústala y guárdala; hasta entonces no se guarda nada.`, 'success');
    }
    /** What generating removes, said before it happens: everything inside, once saved. */
    function confirmGenerate() {
        const aisles = aislesOf(draft).length;
        const elements = elementsOf(draft).length;
        panel.innerHTML = `
            <div class="recode-confirm" role="alertdialog" aria-labelledby="generateTitle">
                <h3 id="generateTitle">Generar reemplaza todo lo que hay adentro</h3>
                <p>Al guardar la propuesta se elimina lo que hay en este almacén (${[
                       aisles ? `${aisles} pasillo${aisles === 1 ? '' : 's'}` : '',
                       elements ? `${elements} elemento${elements === 1 ? '' : 's'}` : ''].filter(Boolean).join(' y ')})
                   y quedan los generados. Las puertas y ventanas se quedan. Si descartas la propuesta, no se pierde nada.</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="generateCancel">Cancelar</button>
                    <button type="button" class="btn btn-delete btn-small" data-btn-icon="check" id="generateOk">Generar de todos modos</button>
                </div>
            </div>`;
        panel.querySelector('#generateCancel').addEventListener('click', paintSelected);
        panel.querySelector('#generateOk').addEventListener('click', generate);
    }
    if (generator) {
        bindGeneratorKind(generator, types);
        generator.addEventListener('submit', (event) => {
            event.preventDefault();
            if (!generator.reportValidity()) return;
            if (pendingCount(savedOpenings, openings)) {
                notify('Guarda primero las puertas y ventanas: la propuesta deja libre el frente de las guardadas.', 'error');
                return;
            }
            if (draft.length) {
                confirmGenerate();
                return;
            }
            generate();
        });
    }
    const openingForm = host.querySelector('#addOpening');
    bindKind(openingForm, true);
    openingForm.addEventListener('submit', (event) => {
        event.preventDefault();
        if (!openingForm.reportValidity()) return;
        const opening = openingFrom(openingForm, { id: crypto.randomUUID(), offset_m: 0 });
        const offset = freeOffset(opening, openings, warehouse.outline);
        if (offset === null) {
            notify('No hay un tramo libre de ese ancho en esa pared.', 'error');
            return;
        }
        openingForm.elements.name.value = '';
        openings = [...openings, { ...opening, offset_m: offset }];
        editor.selectedId = opening.id;
        views.show('2D');
        refresh();
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        mountWarehouse(host, { go, view });
    });

    refresh();
}
