/**
 * Moving products between locations, and the kárdex.
 *
 * Select an element to see what each level holds. «Mover» on a product, or
 * dragging it from the panel onto another element of the plan, moves all or
 * part of it straight to the location chosen (the direct move is visible). «Intercambiar» exchanges two locations
 * straight, each way recorded. Moving with one of the facility's vehicles
 * also says how many trips it takes; by hand needs none. What an order set
 * aside does not move.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, notify, selection, stamp } from '../ui.js';
import { PlanEditor } from '../plan.js';
import { attachPlanFinder, stockedLook } from '../planFinder.js';
import { attachPlan3D } from '../planSwitch.js';
import { aislePart, planLabel } from '../codes.js';

const KINDS = { PUTAWAY: 'Ubicación', RELOCATE: 'Movimiento', PICK: 'Salida', ADJUST: 'Ajuste' };
// Why each move is suggested; the warehouse makes it or ignores it.
const SUGGESTED = {
    CONSOLIDATE: 'Juntar el mismo lote',
    EXPIRY_NEAR_DOOR: 'Vence primero: cerca de la puerta',
    NEARLY_EMPTY: 'Nivel casi vacío'
};

function suggestionsMarkup(items) {
    if (!items.length) return '<p class="muted">Nada que sugerir: el almacén está ordenado.</p>';
    return `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Por qué</th><th>Producto</th><th class="numeric">Cantidad</th><th>Desde</th><th>Hasta</th><th></th></tr></thead>
        <tbody>${items.map((one, index) => `<tr>
            <td>${SUGGESTED[one.kind] || escapeHtml(one.kind)}</td>
            <td><strong>${productMarkup(one)}</strong>${one.lot ? ` · ${escapeHtml(one.lot)}` : ''}</td>
            <td class="numeric">${one.quantity} u.</td>
            <td><span class="code">${escapeHtml(one.from_code)}</span></td>
            <td><span class="code">${escapeHtml(one.to_code)}</span></td>
            <td class="row-actions"><button type="button" class="btn btn-ghost btn-small suggested" data-index="${index}">Mover</button></td>
        </tr>`).join('')}</tbody></table></div>`;
}

function kardexMarkup(movements) {
    return movements.slice(0, 40).map((one) => `<tr>
        <td>${stamp(one.created_at)}</td><td>${KINDS[one.kind] || escapeHtml(one.kind)}</td>
        <td><strong>${productMarkup(one)}</strong>${one.lot ? ` · ${escapeHtml(one.lot)}` : ''}</td>
        <td class="numeric">${one.quantity} u.</td>
        <td><span class="code">${escapeHtml(one.from_code || '—')}</span></td>
        <td><span class="code">${escapeHtml(one.to_code || '—')}</span></td>
        <td>${escapeHtml(one.created_by)}</td></tr>`).join('')
        || '<tr class="empty-row"><td colspan="7">Todavía no hay movimientos en este almacén.</td></tr>';
}

export async function mountMovements(host, { go, view }) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => one.id === selection.facility) || facilities[0];
    if (!facility) {
        host.innerHTML = '<div class="card"><p>Primero crea una instalación.</p></div>';
        return;
    }
    selection.facility = facility.id;
    const warehouses = await listWarehouses(facility.id);
    const current = warehouses.find((one) => one.id === selection.warehouse) || warehouses[0];
    if (!current) {
        host.innerHTML = '<div class="card"><p>Esta instalación todavía no tiene almacenes.</p></div>';
        return;
    }
    selection.warehouse = current.id;
    const [types, layout, stock, kardex, vehicles] = await Promise.all([
        elementTypes(), warehouseLayout(current), WmsService.warehouseStock(current.id),
        WmsService.movements(current.id), WmsService.listVehicles(facility.id).then((one) => one.items)]);
    const warehouse = layout.warehouse;
    const byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
    // A swap being chosen: the first location, waiting for the second.
    let swapping = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Movimientos · ${escapeHtml(current.code)} ${escapeHtml(current.name)}</h1>
            <p>Selecciona un elemento y usa «Mover» en un producto, o arrástralo hasta otro elemento del plano.
               «Intercambiar con…» cambia lo que guardan dos posiciones. Con un vehículo, el sistema dice cuántos viajes hacen falta.</p>
        </div>
        <label class="field warehouse-pick"><span>Mover con</span>
            <select id="vehiclePick"><option value="">A mano, sin vehículo</option>${vehicles.map((one) => `<option
                value="${escapeHtml(one.vehicle_id)}">${escapeHtml(one.name)} · hasta ${Number(one.capacity_kg).toLocaleString('es-BO')} kg</option>`).join('')}
            </select></label>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <div class="plan-layout">
            <section class="card plan-card"><div id="moveFinder"></div><div class="plan-host" id="planHost"></div></section>
            <aside class="card plan-panel" id="movePanel"><p class="muted">Selecciona un elemento para ver qué guarda.</p></aside>
        </div>
        <section class="card">
            <h3>Sugerencias</h3>
            <p class="muted small">Movimientos que ordenarían el almacén. Sólo son sugerencias: tú decides cuáles hacer.</p>
            <div id="suggestions"><p class="muted">Buscando sugerencias…</p></div>
        </section>
        <section class="card">
            <h3>Kárdex</h3>
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Fecha</th><th>Tipo</th><th>Producto</th><th class="numeric">Cantidad</th>
                    <th>Desde</th><th>Hasta</th><th>Usuario</th></tr></thead>
                <tbody>${kardexMarkup(kardex.items)}</tbody>
            </table></div>
        </section>`;

    const panel = host.querySelector('#movePanel');
    const reload = () => mountMovements(host, { go, view });
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const holds = (element) => element.locations.some((spot) => byLabel.has(spot.label_id));
    // By expiry, what expires first is seen where it stands, to bring it near the door.
    const shown = attachPlanFinder(host.querySelector('#moveFinder'), {
        stock, onChange: () => editor.render(), onRanges: reload });
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, openings: layout.openings, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) }
            : stockedLook(item, byLabel, shown, {
                fill: typeOf(item).color, stroke: holds(item) ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                label: `${planLabel(warehouse, layout.coding, item.code)}${holds(item) ? ' ●' : ''}` })),
        onSelect: (item) => (swapping ? chooseSecond(item) : contents(item))
    });
    // A product dragged from the panel is dropped on the 3D view as on the 2D plan, and a load
    // dragged in the 3D view from its location to another element is moved there.
    attachPlan3D({ editor, warehouse, typeOf, stock: byLabel, onDrop: (target, event) => dropOn(target, event),
                   onCarry: (label, target) => carried(label, target) });
    editor.setItems([...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                     ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))]);

    function contents(item) {
        if (!item || item.entity !== 'ELEMENT') {
            panel.innerHTML = '<p class="muted">Selecciona un elemento para ver qué guarda.</p>';
            return;
        }
        panel.innerHTML = `<h3>${escapeHtml(typeOf(item).name || '')}</h3>${item.locations.map((spot) => {
            const held = byLabel.get(spot.label_id);
            return `<div class="move-spot">
                <p class="panel-label">${escapeHtml(spot.code)}${held ? ` · ${held.used_volume_pct}% lleno` : ''}</p>
                ${held ? held.items.map((one, index) => `<div class="move-item" draggable="true"
                        data-label="${escapeHtml(spot.label_id)}" data-index="${index}">
                    <span class="drag-grip" aria-hidden="true">⠿</span>
                    <strong>${productMarkup(one)}</strong>${one.lot ? ` lote ${escapeHtml(one.lot)}` : ''}
                    · ${one.quantity} u.
                    <button type="button" class="btn btn-ghost btn-small move">Mover</button></div>`).join('')
                    : '<p class="muted small">Vacío.</p>'}
                <button type="button" class="btn btn-ghost btn-small swap" data-label="${escapeHtml(spot.label_id)}"
                    data-btn-icon="refresh">Intercambiar con…</button>
            </div>`;
        }).join('')}`;
        panel.querySelectorAll('.move-item').forEach((row) => {
            row.addEventListener('dragstart', (event) => event.dataTransfer.setData('application/x-wms-stock',
                JSON.stringify({ label: row.dataset.label, index: Number(row.dataset.index) })));
            row.querySelector('.move').addEventListener('click', () => {
                const label = row.dataset.label;
                moveForm(label, byLabel.get(label).items[Number(row.dataset.index)], allSpots.filter((one) => one.label_id !== label));
            });
        });
        panel.querySelectorAll('.swap').forEach((button) => {
            button.addEventListener('click', () => {
                swapping = { first: button.dataset.label };
                notify('Elige en el plano el elemento con el que se intercambia.', 'info');
            });
        });
    }

    const vehiclePick = host.querySelector('#vehiclePick');
    // The vehicle chosen stays chosen while the user keeps moving.
    if (vehicles.some((one) => String(one.vehicle_id) === String(selection.vehicle))) vehiclePick.value = selection.vehicle;
    vehiclePick.addEventListener('change', () => { selection.vehicle = vehiclePick.value; });
    const chosenVehicle = () => (vehiclePick.value ? Number(vehiclePick.value) : null);
    const tripsText = (made) => {
        if (made.trips == null) return '';
        const vehicle = vehicles.find((one) => one.vehicle_id === chosenVehicle());
        return ` Con ${vehicle ? vehicle.name : 'el vehículo'}: ${made.trips} viaje${made.trips === 1 ? '' : 's'}.`;
    };

    function codeOf(labelId) {
        const spot = layout.elements.flatMap((one) => one.locations).find((one) => one.label_id === labelId);
        return spot ? spot.code : labelId;
    }

    function chooseSecond(item) {
        if (!item || item.entity !== 'ELEMENT') return;
        const first = swapping.first;
        swapping = null;
        panel.innerHTML = `
            <form id="swapForm" class="panel-form" novalidate>
                <h3>Intercambiar <span class="code">${escapeHtml(codeOf(first))}</span></h3>
                <label class="field"><span>con</span><select name="second">${item.locations.map((spot) =>
                    `<option value="${escapeHtml(spot.label_id)}">${escapeHtml(spot.code)}</option>`).join('')}</select></label>
                <p class="muted small">Lo de <span class="code">${escapeHtml(codeOf(first))}</span> va a la segunda posición y lo de
                   la segunda viene aquí; cada uno tiene que entrar donde estaba el otro.</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="swapCancel">Cancelar</button>
                    <button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Intercambiar</button>
                </div>
            </form>`;
        const form = panel.querySelector('#swapForm');
        form.querySelector('#swapCancel').addEventListener('click', () => contents(null));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            confirmMove(form, 'Intercambiando…', () => WmsService.swap({
                first_label: first, second_label: form.elements.second.value, vehicle_id: chosenVehicle() }),
            (made) => `Intercambio hecho.${tripsText(made)}`);
        });
    }

    // Every location of the warehouse, by code: where «Mover» may send a product.
    const allSpots = layout.elements.flatMap((one) => one.locations)
        .sort((one, other) => one.code.localeCompare(other.code, 'es', { numeric: true }));

    function moveForm(origin, item, targets) {
        panel.innerHTML = `
            <form id="moveForm" class="panel-form" novalidate>
                <h3>Mover <strong>${productMarkup(item)}</strong>${item.lot ? ` lote ${escapeHtml(item.lot)}` : ''}</h3>
                <p>Desde <span class="code">${escapeHtml(codeOf(origin))}</span>, hay ${item.quantity} u..</p>
                <label class="field"><span>Hasta</span><select name="to">${targets.map((spot) =>
                    `<option value="${escapeHtml(spot.label_id)}">${escapeHtml(spot.code)}</option>`).join('')}</select></label>
                <label class="field"><span>Cantidad (u.)</span>
                    <input type="number" name="quantity" min="1" step="1" value="${item.quantity}"></label>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="moveCancel">Cancelar</button>
                    <button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Mover</button>
                </div>
            </form>`;
        const form = panel.querySelector('#moveForm');
        form.querySelector('#moveCancel').addEventListener('click', () => contents(null));
        form.addEventListener('submit', (event) => {
            event.preventDefault();
            const quantity = Number(String(form.elements.quantity.value).replace(',', '.'));
            if (!(quantity > 0)) return;
            confirmMove(form, 'Moviendo…', () => WmsService.move({
                from_label: origin, to_label: form.elements.to.value, sku: item.sku, lot: item.lot, quantity,
                vehicle_id: chosenVehicle() }), (made) => `Movido.${tripsText(made)}`);
        });
    }

    /**
     * Sends a move or a swap once: the form is locked from the click until the
     * warehouse is read again, so a second click cannot send it twice while
     * the answer or the reload takes its time.
     */
    async function confirmMove(form, busyLabel, send, said) {
        if (form.dataset.sending) return;
        form.dataset.sending = '1';
        // The busy state first: it remembers the button as it was, enabled.
        const done = window.SD_UI.setButtonBusy(form.querySelector('[type="submit"]'), busyLabel);
        form.querySelectorAll('button, input, select').forEach((field) => { field.disabled = true; });
        try {
            const made = await send();
            notify(said(made), 'success');
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: nada se movió.'), 'error');
            delete form.dataset.sending;
            form.querySelectorAll('button, input, select').forEach((field) => { field.disabled = false; });
            done();
            return;
        }
        panel.innerHTML = '<p class="muted">Hecho. Actualizando el almacén…</p>';
        await reload();
    }

    const svg = host.querySelector('#planHost svg');
    svg.addEventListener('dragover', (event) => event.preventDefault());
    svg.addEventListener('drop', (event) => {
        event.preventDefault();
        const at = editor.point(event);
        dropOn(editor.itemAt(at.x, at.y), event);
    });

    /**
     * A load carried in the 3D view from its location to an element: the move of what it
     * holds, after choosing the product when the location holds more than one.
     */
    function carried(label, target) {
        const held = byLabel.get(label);
        if (!held || !held.items.length || target.entity !== 'ELEMENT') return;
        if (held.items.length === 1) {
            moveForm(label, held.items[0], target.locations);
            return;
        }
        panel.innerHTML = `<h3>¿Qué mueves de <span class="code">${escapeHtml(codeOf(label))}</span>?</h3>
            ${held.items.map((one, index) => `<div class="move-item"><strong>${productMarkup(one)}</strong>${
                one.lot ? ` lote ${escapeHtml(one.lot)}` : ''} · ${one.quantity} u.
                <button type="button" class="btn btn-ghost btn-small" data-index="${index}">Mover</button></div>`).join('')}`;
        panel.querySelectorAll('[data-index]').forEach((button) => button.addEventListener('click', () =>
            moveForm(label, held.items[Number(button.dataset.index)], target.locations)));
    }

    /** A product from the panel dropped on an element of the plan, 2D or 3D: the move to one of its locations. */
    function dropOn(target, event) {
        const data = event.dataTransfer.getData('application/x-wms-stock');
        if (!data) return;
        const { label, index } = JSON.parse(data);
        if (!target || target.entity !== 'ELEMENT') {
            notify('Suelta el producto sobre un rack, un estante, un palet o una zona de piso.', 'error');
            return;
        }
        moveForm(label, byLabel.get(label).items[index], target.locations);
    }

    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });

    // Read after the page is drawn: the plan and the kárdex never wait for them.
    const suggestionsHost = host.querySelector('#suggestions');
    try {
        const { items } = await WmsService.suggestions(current.id);
        suggestionsHost.innerHTML = suggestionsMarkup(items);
        suggestionsHost.addEventListener('click', (event) => {
            const button = event.target.closest('.suggested');
            if (!button) return;
            const one = items[Number(button.dataset.index)];
            moveForm(one.from_label, one, [{ label_id: one.to_label, code: one.to_code }]);
            panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
    } catch (error) {
        suggestionsHost.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'El servicio no respondió: no hay sugerencias por ahora.'))}</p>`;
    }
}
