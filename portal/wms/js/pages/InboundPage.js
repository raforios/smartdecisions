/**
 * Receipts: what VENDER sent into the warehouse (the one matched to its
 * VENDER code). The service places each receipt by itself as soon as the
 * warehouse is in use: where the same product and lot are, then where the
 * same product is, then the nearest free location. Here the warehouse sees
 * where each part went and what waits, for the warehouse to be in use or
 * for room, and runs it with one click once it can. Quantities in units: a
 * package counts as its product's factor.
 */
import { WmsService } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, selection, stamp } from '../ui.js';
import { occupancyOf, occupancyTitle, PlanEditor } from '../plan.js';
import { attachPlan3D } from '../planSwitch.js';
import { aislePart, planLabel } from '../codes.js';
import { waitingBar, wireWaiting } from './waitingBar.js';

const STATUS = {
    RECEIVED: ['Espera el almacén', 'badge-info'], IN_PROGRESS: ['Espera espacio', 'badge-warn'],
    COMPLETED: ['Ubicado', 'badge-done'], REJECTED: ['Rechazado', 'badge-danger']
};
const pendingOf = (line) => Math.round((line.quantity - line.quantity_done) * 1000) / 1000;
const isWaiting = (receipt) => ['RECEIVED', 'IN_PROGRESS'].includes(receipt.status);

function receiptsMarkup(receipts, selectedId) {
    return receipts.map((one) => {
        const [label, badge] = STATUS[one.status];
        const done = one.lines.filter((line) => pendingOf(line) <= 0).length;
        return `<tr data-id="${escapeHtml(one.request_id)}" class="${one.request_id === selectedId ? 'is-selected' : ''}">
            <td><strong>${escapeHtml(one.request_id)}</strong></td><td>${escapeHtml(one.supplier_name)}</td>
            <td>${escapeHtml(one.description || '—')}</td><td>${stamp(one.received_at)}</td>
            <td class="numeric">${done} / ${one.lines.length}</td>
            <td><span class="badge ${badge}">${label}</span></td></tr>`;
    }).join('') || '<tr class="empty-row"><td colspan="6">Todavía no llegaron ingresos para este almacén.</td></tr>';
}

function linesMarkup(receipt) {
    if (!receipt) return '<p class="muted">Selecciona un ingreso para ver dónde quedó cada línea.</p>';
    const waits = receipt.status === 'RECEIVED' ? 'esperan que el almacén esté en uso' : 'esperan espacio';
    return `<div class="inbound-lines">${receipt.lines.map((line) => {
        const pending = pendingOf(line);
        return `<div class="inbound-line${pending <= 0 ? ' is-done' : ''}">
            <strong>${productMarkup(line)}</strong>${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ''}
            <span>${line.quantity_done} u. ubicadas de ${line.quantity}
                ${line.packages ? `<span class="muted small">(${line.packages} paq. + ${line.units} u.)</span>` : ''}</span>
            ${pending > 0 ? `<span class="badge badge-warn">${pending} u. ${waits}</span>` : ''}
            ${line.placements?.length ? `<p class="placed-in">Ubicado en: ${line.placements.map((part) =>
                `<span class="code" data-label="${escapeHtml(part.label_id)}" title="Ver en el plano">${escapeHtml(part.code)}</span> ${
                    part.quantity}`).join(' · ')}</p>` : ''}
        </div>`;
    }).join('')}</div>`;
}

export async function mountInbound(host, { go, view }) {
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
    const [types, layout, stock, receipts] = await Promise.all([
        elementTypes(), warehouseLayout(current), WmsService.warehouseStock(current.id),
        WmsService.listInbound(current.id).then((answer) => answer.items)]);
    const warehouse = layout.warehouse;
    const byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
    // The receipt chosen before; on a first visit the latest one, so where it went shows at once.
    // An empty value is the user's own choice of none.
    const latest = [...receipts].sort((one, other) => String(other.received_at).localeCompare(String(one.received_at)))[0];
    let selectedId = sessionStorage.getItem('wms_receipt') ?? latest?.request_id ?? '';
    let receipt = receipts.find((one) => one.request_id === selectedId) || null;
    const waiting = receipts.filter(isWaiting).length;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Ingresos · ${escapeHtml(facility.name)}</h1>
            <p>Lo que VENDER envió a este almacén${current.vender_code ? ` (su almacén ${escapeHtml(current.vender_code)})` : ''}.
               Se ubica solo apenas llega: junto al mismo producto y lote, después junto al mismo producto y,
               si no, en el espacio libre más cercano.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <section class="card">
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>N.º</th><th>Proveedor</th><th>Descripción</th><th>Llegó</th>
                    <th class="numeric">Líneas ubicadas</th><th>Estado</th></tr></thead>
                <tbody id="receiptRows">${receiptsMarkup(receipts, selectedId)}</tbody>
            </table></div>
            ${waitingBar(current, waiting ? `${waiting} ingreso(s) esperan.` : '')}
            <div id="receiptLines">${linesMarkup(receipt)}</div>
        </section>
        <div class="plan-layout">
            <section class="card plan-card"><div class="plan-host" id="planHost"></div></section>
            <aside class="card plan-panel" id="planPanel"><p class="muted">Selecciona un elemento para ver qué guarda.</p></aside>
        </div>`;

    const panel = host.querySelector('#planPanel');
    const reload = () => mountInbound(host, { go, view });
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const items = [...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                   ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))];
    const holds = (element) => element.locations.some((spot) => byLabel.has(spot.label_id));
    // Elements the selected receipt placed something in.
    const placedHere = (element) => Boolean(receipt) && receipt.lines.some((line) => (line.placements || [])
        .some((part) => element.locations.some((spot) => spot.label_id === part.label_id)));
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, openings: layout.openings, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) }
            : { kind: 'element', fill: typeOf(item).color, glow: placedHere(item),
                stroke: placedHere(item) || holds(item) ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                label: `${planLabel(warehouse, layout.coding, item.code)}${placedHere(item) ? ' ◆' : holds(item) ? ' ●' : ''}`,
                used: occupancyOf(item, byLabel).average, title: occupancyTitle(item, byLabel) }),
        onSelect: (item) => contents(item)
    });
    // In 3D the elements the selected receipt placed something in are outlined.
    attachPlan3D({ editor, warehouse, typeOf, stock: byLabel, marked: placedHere });
    editor.setItems(items);

    function contents(item) {
        if (!item || item.entity !== 'ELEMENT') {
            panel.innerHTML = '<p class="muted">Selecciona un elemento para ver qué guarda.</p>';
            return;
        }
        // The locations the selected receipt placed something in stand out.
        const placed = new Set((receipt?.lines || []).flatMap((line) => (line.placements || []).map((part) => part.label_id)));
        panel.innerHTML = `<h3>${escapeHtml(typeOf(item).name || '')}</h3>${item.locations.map((spot) => {
            const held = byLabel.get(spot.label_id);
            return `<p class="panel-label${placed.has(spot.label_id) ? ' is-placed' : ''}">${escapeHtml(spot.code)}${
                held ? ` · ${held.used_volume_pct}% lleno` : ''}${placed.has(spot.label_id) ? ' · aquí quedó el ingreso' : ''}</p>
                ${held ? `<ul class="change-list">${held.items.map((one) => `<li><strong>${productMarkup(one)}</strong>
                    ${one.lot ? `lote ${escapeHtml(one.lot)}` : ''}${one.expiry_date ? ` · vence ${escapeHtml(one.expiry_date)}` : ''}
                    · ${one.quantity} u.</li>`).join('')}</ul>`
                    : '<p class="muted small">Vacío.</p>'}`;
        }).join('')}`;
    }

    wireWaiting(host, current, reload);
    host.querySelector('#receiptRows').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        // A second click on the same receipt closes it.
        selectedId = row.dataset.id === selectedId ? '' : row.dataset.id;
        sessionStorage.setItem('wms_receipt', selectedId);
        receipt = receipts.find((one) => one.request_id === selectedId) || null;
        host.querySelector('#receiptRows').innerHTML = receiptsMarkup(receipts, selectedId);
        host.querySelector('#receiptLines').innerHTML = linesMarkup(receipt);
        editor.render();
        contents(items.find((one) => one.id === editor.selectedId) || null);
    });
    // A location where a line was placed, clicked: its element chosen on the plan, with what it holds.
    host.querySelector('#receiptLines').addEventListener('click', (event) => {
        const code = event.target.closest('.code[data-label]');
        if (!code) return;
        const element = items.find((one) => one.entity === 'ELEMENT'
            && one.locations.some((spot) => spot.label_id === code.dataset.label));
        if (!element) return;
        editor.select(element.id);
        host.querySelector('.plan-card').scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });
}
