/**
 * Receipts: what VENDER sent into the warehouse (the one matched to its
 * VENDER code), placed on the plan. Quantities in units: a package counts
 * as its product's factor.
 *
 * A line is dragged onto a rack, a shelf, a pallet or a floor area; the
 * service says how much of it fits there and proposes where the rest would
 * go (the same rack first, then the nearest). The person placing it edits
 * the proposal and confirms: the decision is theirs. A product already in
 * the warehouse gets its proposal beside itself without dragging;
 * «Proponer» asks for it on any line.
 */
import { WmsService, errorText, reasonText, rejectedText } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, notify, numberOf, selection, stamp } from '../ui.js';
import { occupancyOf, occupancyTitle, PlanEditor } from '../plan.js';
import { aislePart, planLabel } from '../codes.js';
import { sampleCatalog, sampleReceipt, sampleSuppliers, sampleWarehouses } from '../samples.js';

const STATUS = {
    RECEIVED: ['Recibido', 'badge-info'], IN_PROGRESS: ['En proceso', 'badge-warn'],
    COMPLETED: ['Ejecutado', 'badge-done'], REJECTED: ['Rechazado', 'badge-danger']
};
const pendingOf = (line) => Math.round((line.quantity - line.quantity_done) * 1000) / 1000;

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
    if (!receipt) return '<p class="muted">Selecciona un ingreso para ver sus líneas.</p>';
    return `<div class="inbound-lines">${receipt.lines.map((line, index) => {
        const pending = pendingOf(line);
        return `<div class="inbound-line${pending <= 0 ? ' is-done' : ''}" draggable="${pending > 0}"
                     data-line="${index + 1}">
            <strong>${productMarkup(line)}</strong>${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ''}
            <span>${pending > 0 ? `${pending} u. por ubicar de ${line.quantity}` : `${line.quantity} u. ubicadas`}
                ${line.packages ? `<span class="muted small">(${line.packages} paq. + ${line.units} u.)</span>` : ''}</span>
            ${line.placements?.length ? `<p class="placed-in">Ubicado en: ${line.placements.map((part) =>
                `<span class="code">${escapeHtml(part.code)}</span> ${part.quantity}`).join(' · ')}</p>` : ''}
            ${pending > 0 ? '<button type="button" class="btn btn-ghost btn-small propose" data-btn-icon="play">Proponer</button>' : ''}
        </div>`;
    }).join('')}</div>
    <p class="muted small">Arrastra una línea hasta un rack, un estante, un palet o una zona de piso del plano.</p>`;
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
    const codeOf = new Map(layout.elements.flatMap((one) => one.locations.map((spot) => [spot.label_id, spot.code])));
    let selectedId = sessionStorage.getItem('wms_receipt');
    let receipt = receipts.find((one) => one.request_id === selectedId) || null;
    // The proposal being edited: the line and, per location, how much and how much fits there.
    let editing = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Ingresos · ${escapeHtml(facility.name)}</h1>
            <p>Lo que VENDER envió a este almacén${current.vender_code ? ` (su almacén ${escapeHtml(current.vender_code)})` : ''}.
               Ubícalo en el plano: el sistema propone, tú decides.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <section class="card">
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" data-btn-icon="plus" id="simulate">Simular un ingreso de VENDER</button>
            </div>
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>N.º</th><th>Proveedor</th><th>Descripción</th><th>Llegó</th>
                    <th class="numeric">Líneas listas</th><th>Estado</th></tr></thead>
                <tbody id="receiptRows">${receiptsMarkup(receipts, selectedId)}</tbody>
            </table></div>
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
    // Elements the proposal being edited sends part of the line to.
    const proposed = (element) => Boolean(editing) && editing.rows.some((row) =>
        row.quantity > 0 && element.locations.some((spot) => spot.label_id === row.label_id));
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) }
            : { kind: 'element', fill: proposed(item) ? 'var(--plan-selected)' : typeOf(item).color,
                stroke: holds(item) || proposed(item) ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                label: `${planLabel(warehouse, layout.coding, item.code)}${proposed(item) ? ' ◆' : holds(item) ? ' ●' : ''}`,
                used: occupancyOf(item, byLabel).average, title: occupancyTitle(item, byLabel) }),
        onSelect: (item) => contents(item)
    });
    editor.setItems(items);

    function contents(item) {
        if (!item || item.entity !== 'ELEMENT') {
            panel.innerHTML = '<p class="muted">Selecciona un elemento para ver qué guarda.</p>';
            return;
        }
        panel.innerHTML = `<h3>${escapeHtml(typeOf(item).name || '')}</h3>${item.locations.map((spot) => {
            const held = byLabel.get(spot.label_id);
            return `<p class="panel-label">${escapeHtml(spot.code)}${held ? ` · ${held.used_volume_pct}% lleno` : ''}</p>
                ${held ? `<ul class="change-list">${held.items.map((one) => `<li><strong>${productMarkup(one)}</strong>
                    ${one.lot ? `lote ${escapeHtml(one.lot)}` : ''} · ${one.quantity} u.</li>`).join('')}</ul>`
                    : '<p class="muted small">Vacío.</p>'}`;
        }).join('')}`;
    }

    const labelElement = new Map(layout.elements.flatMap((one) => one.locations.map((spot) => [spot.label_id, one])));

    /** How much of the line fits in a location now (what it holds counted, not this proposal). */
    async function fitsAt(lineNumber, labelId) {
        const answer = await WmsService.proposal(receipt.request_id, lineNumber, labelId);
        return answer.chosen ? answer.chosen.fits : 0;
    }

    function rowMarkup(row, index) {
        const element = labelElement.get(row.label_id);
        const levels = element ? element.locations : [{ label_id: row.label_id, code: codeOf.get(row.label_id) || row.label_id }];
        return `<div class="place-row" draggable="true" data-row="${index}">
            <span class="drag-grip" aria-hidden="true">⠿</span>
            <select name="spot${index}" aria-label="Ubicación">${levels.map((spot) => `<option value="${escapeHtml(spot.label_id)}"
                ${spot.label_id === row.label_id ? 'selected' : ''}>${escapeHtml(spot.code)}</option>`).join('')}</select>
            <input type="number" name="q${index}" min="0" step="1" value="${row.quantity}" aria-label="Cantidad">
            <span class="muted small">caben ${row.fits}</span>
        </div>`;
    }

    function paintProposal() {
        const placed = editing.rows.reduce((sum, row) => sum + (row.quantity || 0), 0);
        const left = Math.round((editing.pending - placed) * 1000) / 1000;
        panel.innerHTML = `
            <form id="placeForm" class="panel-form" novalidate>
                <h3>Ubicar ${editing.pending} u.</h3>
                ${editing.message ? `<p>${editing.message}</p>` : ''}
                <p class="muted small">Corrige la propuesta: cambia el nivel o la cantidad, o arrastra una fila hasta
                   otro elemento del plano.</p>
                <div class="place-rows">${editing.rows.map(rowMarkup).join('')
                    || '<p class="site-problem">No hay lugar en este almacén para esta línea.</p>'}</div>
                ${left > 0 ? `<p class="site-problem">Sin lugar todavía: ${left} u.</p>` : ''}
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="placeCancel">Cancelar</button>
                    ${editing.rows.length ? '<button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Ubicar</button>' : ''}
                </div>
            </form>`;
        editor.render();
        const form = panel.querySelector('#placeForm');
        form.querySelector('#placeCancel').addEventListener('click', () => {
            editing = null;
            editor.render();
            contents(null);
        });
        form.querySelectorAll('.place-row').forEach((element) => {
            const index = Number(element.dataset.row);
            element.addEventListener('dragstart', (event) => event.dataTransfer.setData('application/x-wms-row', String(index)));
            element.querySelector('input').addEventListener('change', (event) => {
                editing.rows[index].quantity = Number(event.target.value) || 0;
                paintProposal();
            });
            element.querySelector('select').addEventListener('change', async (event) => {
                await moveRow(index, event.target.value);
            });
        });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const allocations = editing.rows.filter((row) => row.quantity > 0)
                .map((row) => ({ label_id: row.label_id, quantity: row.quantity }));
            if (!allocations.length) return;
            try {
                const result = await WmsService.place(receipt.request_id, { line_number: editing.lineNumber, allocations });
                notify(result.status === 'COMPLETED' ? 'Ingreso ejecutado: todo quedó ubicado.' : 'Ubicado.', 'success');
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: no se ubicó nada.'), 'error');
                return;
            }
            editing = null;
            await reload();
        });
    }

    /** A row of the proposal goes to another location; its quantity stays within what fits there. */
    async function moveRow(index, labelId) {
        const row = editing.rows[index];
        const room = await fitsAt(editing.lineNumber, labelId);
        Object.assign(row, { label_id: labelId, fits: room, quantity: Math.min(row.quantity, room) });
        // The first sentence spoke of where the line was dropped: no longer true.
        editing.message = '';
        paintProposal();
    }

    async function propose(lineNumber, labelId) {
        let proposal;
        try {
            proposal = await WmsService.proposal(receipt.request_id, lineNumber, labelId);
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió.'), 'error');
            return;
        }
        const chosen = proposal.chosen;
        const fits = await Promise.all(proposal.proposal.map((one) => (chosen && one.label_id === chosen.label_id
            ? chosen.fits : fitsAt(lineNumber, one.label_id))));
        editing = {
            lineNumber, pending: proposal.pending,
            rows: proposal.proposal.map((one, index) => ({ label_id: one.label_id, quantity: one.quantity, fits: fits[index] })),
            message: chosen ? (proposal.fits_all
                ? `En <span class="code">${escapeHtml(chosen.code)}</span> cabe todo.`
                : `En <span class="code">${escapeHtml(chosen.code)}</span> caben ${chosen.fits}; el resto va a las posiciones más cercanas.`)
                : 'Junto a donde ya está el producto.'
        };
        paintProposal();
    }

    // A line dragged onto the plan starts a proposal there; a row of the proposal
    // dragged onto another element moves that part to it.
    const svg = host.querySelector('#planHost svg');
    svg.addEventListener('dragover', (event) => event.preventDefault());
    svg.addEventListener('drop', async (event) => {
        event.preventDefault();
        const at = editor.point(event);
        const item = editor.itemAt(at.x, at.y);
        const row = event.dataTransfer.getData('application/x-wms-row');
        const lineNumber = Number(event.dataTransfer.getData('text/plain'));
        if (!receipt || !item || item.entity !== 'ELEMENT') {
            notify('Suelta sobre un rack, un estante, un palet o una zona de piso.', 'error');
            return;
        }
        if (row !== '' && editing) {
            await moveRow(Number(row), item.locations[0].label_id);
            return;
        }
        if (!lineNumber) return;
        editor.select(item.id);
        propose(lineNumber, item.locations[0].label_id);
    });

    function wireLines() {
        host.querySelectorAll('.inbound-line[draggable="true"]').forEach((card) => {
            card.addEventListener('dragstart', (event) => event.dataTransfer.setData('text/plain', card.dataset.line));
            card.querySelector('.propose')?.addEventListener('click', () => propose(Number(card.dataset.line), null));
        });
    }
    /**
     * A product that is already in the warehouse is placed beside itself by
     * default: its proposal shows on its own, to
     * confirm or correct.
     */
    function autoPropose() {
        if (!receipt) return;
        const stored = new Set(stock.locations.flatMap((one) => one.items.map((item) => item.sku)));
        const index = receipt.lines.findIndex((line) => pendingOf(line) > 0 && stored.has(line.sku));
        if (index >= 0) propose(index + 1, null);
    }

    wireLines();
    autoPropose();

    host.querySelector('#receiptRows').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        selectedId = row.dataset.id;
        sessionStorage.setItem('wms_receipt', selectedId);
        receipt = receipts.find((one) => one.request_id === selectedId);
        host.querySelector('#receiptRows').innerHTML = receiptsMarkup(receipts, selectedId);
        host.querySelector('#receiptLines').innerHTML = linesMarkup(receipt);
        wireLines();
        autoPropose();
    });
    /**
     * Sends what VENDER would send: its suppliers, warehouses and catalog,
     * then a receipt into this warehouse's VENDER code, and opens it.
     */
    async function simulate(button) {
        const done = window.SD_UI.setButtonBusy(button, 'Enviando…');
        try {
            await WmsService.sendSuppliers(sampleSuppliers());
            await WmsService.sendVenderWarehouses(sampleWarehouses());
            await WmsService.sendCatalog(sampleCatalog());
            if (!current.vender_code) {
                notify('VENDER envió sus proveedores, almacenes y catálogo. Asocia este almacén a uno de VENDER '
                       + 'en «Plano de la instalación» para recibir sus ingresos.', 'info');
                return;
            }
            const accepted = await WmsService.sendInbound(sampleReceipt(current.vender_code), `SIM-${Date.now()}`);
            if (!accepted.request_id) {
                notify(`No entró el ingreso: ${accepted.reason ? reasonText(accepted.reason)
                    : rejectedText(accepted.lines_rejected)}.`, 'error');
                return;
            }
            sessionStorage.setItem('wms_receipt', accepted.request_id);
            const aside = accepted.lines_rejected.length ? ` Apartadas: ${rejectedText(accepted.lines_rejected)}.` : '';
            notify(`Llegó el ingreso ${accepted.request_id} con ${accepted.lines_received} línea${accepted.lines_received === 1 ? '' : 's'}.${aside}`,
                   aside ? 'info' : 'success');
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el ingreso no llegó.'), 'error');
            return;
        } finally {
            done();
        }
        await reload();
    }
    host.querySelector('#simulate').addEventListener('click', (event) => simulate(event.currentTarget));
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });
}
