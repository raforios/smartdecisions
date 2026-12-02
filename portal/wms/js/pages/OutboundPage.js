/**
 * Dispatch orders: what VENDER sent out of the warehouse (the one matched
 * to its VENDER code). VENDER already moved the stock, so the service takes
 * each order out by itself (the lot asked for first, then the oldest
 * expiry) and this page is the guide to retrieve it: which product, from
 * which location and how much. The plan marks each location of the order
 * with what to take there and a suggested walk from one to the next; a
 * location clicked shows its product, lot and expiry. What is not in stock
 * yet waits for its receipt; an order that closed short is an inventory
 * break.
 */
import { WmsService } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, selection, stamp } from '../ui.js';
import { PlanEditor } from '../plan.js';
import { attachPlan3D } from '../planSwitch.js';
import { aislePart, planLabel } from '../codes.js';
import { waitingBar, wireWaiting } from './waitingBar.js';
import { expiryChip } from '../planFinder.js';

const STATUS = {
    RECEIVED: ['Espera el almacén', 'badge-info'], IN_PROGRESS: ['Espera ingreso', 'badge-warn'],
    COMPLETED: ['Ejecutado', 'badge-done'], SHORT: ['Con faltante', 'badge-danger']
};
const isOpen = (order) => ['RECEIVED', 'IN_PROGRESS'].includes(order.status);
const units = (value) => Math.round(value * 1000) / 1000;
const byCode = (one, other) => one.code.localeCompare(other.code, 'es', { numeric: true });

function ordersMarkup(orders, selectedId) {
    return orders.map((one) => {
        const [label, badge] = STATUS[one.status];
        return `<tr data-id="${escapeHtml(one.order_id)}" class="${one.order_id === selectedId ? 'is-selected' : ''}">
            <td><strong>${escapeHtml(one.order_id)}</strong></td><td>${escapeHtml(one.supplier_name)}</td>
            <td>${escapeHtml(one.description || '—')}</td><td>${stamp(one.received_at)}</td>
            <td><span class="badge ${badge}">${label}</span>
                ${one.inventory_break ? ' <span class="badge badge-danger">Quiebre de inventario</span>' : ''}</td></tr>`;
    }).join('') || '<tr class="empty-row"><td colspan="5">Todavía no llegaron pedidos de salida para este almacén.</td></tr>';
}

/**
 * The elements the order is taken from, in the suggested walk: from the
 * first by code, always to the nearest one left.
 */
function walkOf(order, elementOf) {
    if (!order) return [];
    const stops = new Map();
    order.lines.forEach((line) => line.locations.forEach((spot) => {
        const element = elementOf.get(spot.label_id);
        if (element && !stops.has(element.id)) stops.set(element.id, element);
    }));
    const left = [...stops.values()].sort(byCode);
    const centre = (one) => ({ x: one.pos_x_m + one.width_m / 2, y: one.pos_y_m + one.length_m / 2 });
    const walk = left.length ? [left.shift()] : [];
    while (left.length) {
        const here = centre(walk[walk.length - 1]);
        left.sort((one, other) => Math.hypot(centre(one).x - here.x, centre(one).y - here.y)
            - Math.hypot(centre(other).x - here.x, centre(other).y - here.y));
        walk.push(left.shift());
    }
    return walk;
}

function spotMarkup(line, spot, stopOf, chosen, ranges) {
    const expiry = spot.expiry_date ? ` · ${expiryChip(spot.expiry_date, ranges)}` : '';
    // Taken from what the initial load has not found yet: it has no location to walk to.
    if (spot.to_place) {
        return `<li class="is-to-place"><span class="badge badge-warn">Por ubicar</span>
            ${spot.lot ? `lote ${escapeHtml(spot.lot)}` : ''}${expiry}
            · <strong>${spot.quantity} u.</strong>
            <span class="muted small">de la carga inicial, todavía sin ubicación en el WMS</span></li>`;
    }
    return `<li class="${chosen ? 'is-chosen' : ''}"><span class="stop-number">${stopOf(spot.label_id)}</span>
        <span class="code">${escapeHtml(spot.code)}</span>
        ${spot.lot ? `lote ${escapeHtml(spot.lot)}` : ''}${expiry}
        ${line.lot && spot.lot !== line.lot ? '<span class="badge badge-warn">otro lote</span>' : ''}
        · <strong>${spot.quantity} u.</strong></li>`;
}

/**
 * The lines in the order the walk reaches them, each with its locations in
 * that order; what is still to place, with no location, goes last.
 */
function walkOrder(lines, stopOf) {
    const stop = (spot) => (spot.to_place ? Infinity : stopOf(spot.label_id));
    const first = (line) => Math.min(...line.locations.map(stop), Infinity);
    return lines.map((line) => ({ ...line, locations: [...line.locations]
        .sort((one, other) => stop(one) - stop(other)) }))
        .sort((one, other) => first(one) - first(other));
}

function guideMarkup(order, stopOf, chosenElement, ranges) {
    if (!order) return '<p class="muted">Selecciona un pedido para ver su guía de retiro.</p>';
    const open = isOpen(order);
    const inElement = (spot) => Boolean(chosenElement)
        && chosenElement.locations.some((one) => one.label_id === spot.label_id);
    return `
        ${order.inventory_break ? `<p class="site-problem">Quiebre de inventario: no había existencias para todo lo
            que pide este pedido. VENDER lo recibe como faltante.</p>` : ''}
        ${order.status === 'RECEIVED' ? `<p class="muted">Espera que el almacén esté en uso: recién ahí se arma su
            guía.</p>` : ''}
        ${chosenElement ? `<p class="panel-label">En el elemento marcado
            <button type="button" class="btn btn-ghost btn-small" data-btn-icon="close" id="wholeGuide">Ver toda la guía</button></p>` : ''}
        <ul class="pick-list">${walkOrder(order.lines, stopOf).map((line) => {
            const spots = line.locations.filter((spot) => !chosenElement || inElement(spot));
            if (chosenElement && !spots.length) return '';
            return `<li class="${line.shortage <= 0 ? 'is-done' : ''}">
                <div class="pick-head">
                    <strong>${productMarkup(line)}</strong>
                    <span>${line.quantity} u.${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ''}</span>
                    ${line.packages ? `<span class="muted small">${line.packages} paq. + ${line.units} u.</span>` : ''}
                    ${line.shortage > 0 ? (open
                        ? `<span class="badge badge-warn">Espera ${line.shortage}</span>`
                        : `<span class="badge badge-danger">Faltan ${line.shortage}</span>`) : ''}
                </div>
                <ol class="pick-spots">${spots.map((spot) => spotMarkup(line, spot, stopOf, inElement(spot), ranges)).join('')
                    || `<li class="muted">${open ? 'Nada todavía: sale apenas se ubique lo que llega.'
                        : 'Nada: no había existencias.'}</li>`}</ol>
            </li>`;
        }).join('')}</ul>`;
}

export async function mountOutbound(host, { go, view }) {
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
    // Without the ranges the guide still works: each stop shows only its date.
    const [types, layout, orders, ranges] = await Promise.all([
        elementTypes(), warehouseLayout(current),
        WmsService.listOutbound(current.id).then((answer) => answer.items),
        WmsService.expiryRanges().catch(() => null)]);
    const warehouse = layout.warehouse;
    const elementOf = new Map(layout.elements.flatMap((one) => one.locations.map((spot) => [spot.label_id, one])));
    let selectedId = sessionStorage.getItem('wms_order');
    let order = orders.find((one) => one.order_id === selectedId) || null;
    let chosen = null;
    let walk = walkOf(order, elementOf);
    const waiting = orders.filter((one) => one.status === 'RECEIVED').length;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Salidas · ${escapeHtml(facility.name)}</h1>
            <p>Los pedidos que VENDER envió para este almacén${current.vender_code ? ` (su almacén ${escapeHtml(current.vender_code)})` : ''}.
               VENDER ya registró la salida: cada pedido sale solo, primero del lote pedido y, si no alcanza, de lo que
               vence antes. Ve con la guía a retirarlo: el plano marca cada ubicación con lo que hay que sacar y un
               recorrido sugerido.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <section class="card">
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>N.º</th><th>Proveedor</th><th>Descripción</th><th>Llegó</th><th>Estado</th></tr></thead>
                <tbody id="orderRows">${ordersMarkup(orders, selectedId)}</tbody>
            </table></div>
            ${waitingBar(current, waiting ? `${waiting} salida(s) esperan.` : '')}
        </section>
        <div class="plan-layout">
            <section class="card plan-card"><div class="plan-host" id="planHost"></div></section>
            <aside class="card plan-panel" id="guidePanel"></aside>
        </div>`;

    const panel = host.querySelector('#guidePanel');
    const reload = () => mountOutbound(host, { go, view });
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const stopOf = (labelId) => walk.indexOf(elementOf.get(labelId)) + 1;
    // What the order takes out of an element, in units.
    const takenFrom = (element) => (order ? units(order.lines.reduce((sum, line) => sum + line.locations
        .filter((spot) => element.locations.some((one) => one.label_id === spot.label_id))
        .reduce((part, spot) => part + spot.quantity, 0), 0)) : 0);
    // Each stop at the start of its element, clear of the code in its middle.
    const routeOf = () => walk.map((element) => ({ x: element.pos_x_m + Math.min(0.9, element.width_m / 4),
                                                   y: element.pos_y_m + element.length_m / 2 }));
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, openings: layout.openings, locked: true, route: routeOf(),
        look: (item) => {
            if (item.entity === 'AISLE') {
                return { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) };
            }
            const taken = takenFrom(item);
            return { kind: 'element', fill: typeOf(item).color,
                     stroke: taken ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                     label: `${planLabel(warehouse, layout.coding, item.code)}${taken ? ' ★' : ''}`,
                     sub: taken ? `sacar ${taken} u.` : '',
                     title: taken ? `${item.locations.map((spot) => spot.code).join(', ')}: sacar ${taken} u.`
                         : item.locations.map((spot) => spot.code).join(', ') };
        },
        onSelect: (item) => {
            chosen = item && item.entity === 'ELEMENT' && takenFrom(item) ? item : null;
            paintGuide();
        }
    });
    // In 3D the guide's route runs on the floor and what the order takes out of is outlined.
    attachPlan3D({ editor, warehouse, typeOf, stock: () => WmsService.warehouseStock(current.id),
                   marked: (item) => takenFrom(item) > 0 });
    const items = [...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                   ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))];
    editor.setItems(items);

    function paintGuide() {
        panel.innerHTML = guideMarkup(order, stopOf, chosen, ranges);
        panel.querySelector('#wholeGuide')?.addEventListener('click', () => editor.select(null));
    }
    paintGuide();

    wireWaiting(host, current, reload);
    host.querySelector('#orderRows').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        selectedId = row.dataset.id;
        sessionStorage.setItem('wms_order', selectedId);
        order = orders.find((one) => one.order_id === selectedId);
        walk = walkOf(order, elementOf);
        editor.route = routeOf();
        host.querySelector('#orderRows').innerHTML = ordersMarkup(orders, selectedId);
        editor.select(null);
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });
}
