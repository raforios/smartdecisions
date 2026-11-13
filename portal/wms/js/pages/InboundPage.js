/**
 * Receipts: what VENDER sent to the facility's city, placed on the plan.
 *
 * A line is dragged onto a rack, a shelf, a pallet or a floor area; the
 * service says how much of it fits there and proposes where the rest would
 * go (the same rack first, then the nearest). The person placing it edits
 * the proposal and confirms: the decision is theirs. A product already in
 * the warehouse gets its proposal beside itself without dragging;
 * «Proponer» asks for it on any line.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, notify, numberOf, selection, stamp } from '../ui.js';
import { PlanEditor } from '../plan.js';

const STATUS = {
    RECEIVED: ['Recibido', 'badge-info'], IN_PROGRESS: ['En proceso', 'badge-warn'],
    COMPLETED: ['Ejecutado', ''], REJECTED: ['Rechazado', 'badge-danger']
};
const KINDS = { INITIAL: 'Carga inicial', RECEIPT: 'Ingreso' };
const pendingOf = (line) => Math.round((line.quantity - line.quantity_done) * 1000) / 1000;

/** A receipt like the contract's example, for the demo: VENDER is not connected yet. */
function sampleReceipt(city) {
    const stampText = new Date().toISOString().replace(/\D/g, '').slice(0, 12);
    return {
        key: `SIM-${stampText}`,
        body: {
            kind: 'RECEIPT', city, reference: `SIM-${stampText}`,
            document_date: new Date().toISOString().slice(0, 10),
            supplier: { code: 'P-0045', name: 'Molinos del Valle S.R.L.' },
            lines: [{
                product: {
                    sku: 'NUT-GALL-40', description: 'Alimento balanceado gallinas ponedoras 40 kg',
                    category: 'Avícola', brand: 'PROANI', tracks_lot: true, tracks_expiry: true,
                    base_unit: 'SACO',
                    presentations: [
                        { unit: 'SACO', factor: 1, length_cm: 80, width_cm: 50, height_cm: 15, weight_kg: 40.2 },
                        { unit: 'PALET', factor: 40, length_cm: 120, width_cm: 100, height_cm: 165, weight_kg: 1630 }
                    ]
                },
                unit: 'SACO', quantity: 320, lot: 'L-2611-07', expiry_date: '2027-05-07'
            }]
        }
    };
}

function receiptsMarkup(receipts, selectedId) {
    return receipts.map((one) => {
        const [label, badge] = STATUS[one.status];
        const done = one.lines.filter((line) => pendingOf(line) <= 0).length;
        return `<tr data-id="${escapeHtml(one.request_id)}" class="${one.request_id === selectedId ? 'is-selected' : ''}">
            <td><strong>${escapeHtml(one.reference)}</strong></td><td>${KINDS[one.kind]}</td>
            <td>${escapeHtml(one.supplier_name || '—')}</td><td>${stamp(one.received_at)}</td>
            <td class="numeric">${done} / ${one.lines.length}</td>
            <td><span class="badge ${badge}">${label}</span></td></tr>`;
    }).join('') || '<tr class="empty-row"><td colspan="6">Todavía no llegaron ingresos para esta ciudad.</td></tr>';
}

function linesMarkup(receipt) {
    if (!receipt) return '<p class="muted">Selecciona un ingreso para ver sus líneas.</p>';
    return `<div class="inbound-lines">${receipt.lines.map((line, index) => {
        const pending = pendingOf(line);
        return `<div class="inbound-line${pending <= 0 ? ' is-done' : ''}" draggable="${pending > 0}"
                     data-line="${index + 1}">
            <strong>${escapeHtml(line.sku)}</strong>${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ''}
            <span>${pending > 0 ? `${pending} ${escapeHtml(line.unit)} por ubicar de ${line.quantity}`
                : `${line.quantity} ${escapeHtml(line.unit)} ubicados`}</span>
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
        WmsService.listInbound(facility.city).then((answer) => answer.items)]);
    const warehouse = layout.warehouse;
    const byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
    const codeOf = new Map(layout.elements.flatMap((one) => one.locations.map((spot) => [spot.label_id, spot.code])));
    let selectedId = sessionStorage.getItem('wms_receipt');
    let receipt = receipts.find((one) => one.request_id === selectedId) || null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Ingresos · ${escapeHtml(facility.name)}</h1>
            <p>Lo que VENDER envió para ${escapeHtml(facility.city)}. Ubícalo en el plano: el sistema propone, tú decides.</p>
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
                <thead><tr><th>Documento</th><th>Tipo</th><th>Proveedor</th><th>Llegó</th>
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
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: `P${item.number}` }
            : { kind: 'element', fill: typeOf(item).color, stroke: holds(item) ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                label: `${item.locations[0]?.code.replace(`A${warehouse.number}`, '').replace(/N\d+$/, '') || ''}${holds(item) ? ' ●' : ''}`,
                title: item.locations.map((spot) => spot.code).join(', ') }),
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
                ${held ? `<ul class="change-list">${held.items.map((one) => `<li><strong>${escapeHtml(one.sku)}</strong>
                    ${one.lot ? `lote ${escapeHtml(one.lot)}` : ''} · ${one.quantity} ${escapeHtml(one.base_unit)}</li>`).join('')}</ul>`
                    : '<p class="muted small">Vacío.</p>'}`;
        }).join('')}`;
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
        panel.innerHTML = `
            <form id="placeForm" class="panel-form" novalidate>
                <h3>Ubicar ${proposal.pending} ${escapeHtml(proposal.unit)}</h3>
                ${chosen ? `<p>${chosen.fits_all || proposal.fits_all
                    ? `En <span class="code">${escapeHtml(chosen.code)}</span> cabe todo.`
                    : `En <span class="code">${escapeHtml(chosen.code)}</span> caben ${chosen.fits}; el resto va a las posiciones más cercanas.`}</p>` : ''}
                ${proposal.proposal.map((one, index) => `
                    <label class="field"><span class="code">${escapeHtml(codeOf.get(one.label_id) || one.label_id)}</span>
                        <input type="number" name="q${index}" min="0" step="1" value="${one.quantity}"></label>`).join('')
                    || '<p class="site-problem">No hay lugar en este almacén para esta línea.</p>'}
                ${proposal.unplaced > 0 ? `<p class="site-problem">Sin lugar: ${proposal.unplaced} ${escapeHtml(proposal.unit)}.</p>` : ''}
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="placeCancel">Cancelar</button>
                    ${proposal.proposal.length ? '<button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Ubicar</button>' : ''}
                </div>
            </form>`;
        const form = panel.querySelector('#placeForm');
        form.querySelector('#placeCancel').addEventListener('click', () => contents(null));
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const allocations = proposal.proposal.map((one, index) => ({ label_id: one.label_id,
                quantity: numberOf(form, `q${index}`, 0) })).filter((one) => one.quantity > 0);
            if (!allocations.length) return;
            try {
                const result = await WmsService.place(receipt.request_id, { line_number: lineNumber, allocations });
                notify(result.status === 'COMPLETED' ? 'Ingreso ejecutado: todo quedó ubicado.' : 'Ubicado.', 'success');
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: no se ubicó nada.'), 'error');
                return;
            }
            await reload();
        });
    }

    // Lines are dragged onto the plan; the element under the drop is where they go.
    const svg = host.querySelector('#planHost svg');
    svg.addEventListener('dragover', (event) => event.preventDefault());
    svg.addEventListener('drop', (event) => {
        event.preventDefault();
        const lineNumber = Number(event.dataTransfer.getData('text/plain'));
        const at = editor.point(event);
        const item = editor.itemAt(at.x, at.y);
        if (!receipt || !lineNumber || !item || item.entity !== 'ELEMENT') {
            notify('Suelta la línea sobre un rack, un estante, un palet o una zona de piso.', 'error');
            return;
        }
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
     * default (Rafael, 13-nov-2026): its proposal shows on its own, to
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
    host.querySelector('#simulate').addEventListener('click', async (event) => {
        const done = window.SD_UI.setButtonBusy(event.currentTarget, 'Enviando…');
        const sample = sampleReceipt(facility.city);
        try {
            const accepted = await WmsService.sendInbound(sample.body, sample.key);
            sessionStorage.setItem('wms_receipt', accepted.request_id);
            notify(`Llegó el ingreso ${sample.body.reference} con ${accepted.lines_received} línea.`, 'success');
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el ingreso no llegó.'), 'error');
            return;
        } finally {
            done();
        }
        await reload();
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });
}
