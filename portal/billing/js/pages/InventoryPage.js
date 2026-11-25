/**
 * InventoryPage — the stock by hand and its card (kárdex).
 *
 * The initial inventory creates lots with their cost, price and expiry; any
 * other adjustment moves units of a lot that exists, up or down, with its
 * reason. A faulty product is exchanged with an adjustment of its own: the
 * faulty unit comes back and is written off, and the new one leaves — no
 * document to the SIN and no money. The stock card shows every movement.
 */
import { BillingService, errorText, workingPoint } from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, stamp, todayIso, rowIcon } from '../ui.js';

const REASON_LABELS = {
    INITIAL_LOAD: 'Inventario inicial',
    COUNT: 'Conteo',
    DAMAGE: 'Dañado',
    EXPIRED: 'Vencido',
    DEFECT: 'Producto fallado (cambio)',
    OTHER: 'Otro'
};
const MOVEMENT_LABELS = {
    INITIAL: 'Inventario inicial', PURCHASE: 'Compra', PURCHASE_REVERSAL: 'Compra revertida',
    SALE: 'Venta', SALE_REVERSAL: 'Venta anulada', RETURN: 'Devolución',
    RETURN_REVERSAL: 'Devolución anulada', ADJUSTMENT: 'Ajuste', TRANSFER_OUT: 'Traspaso enviado',
    TRANSFER_IN: 'Traspaso recibido'
};

let catalogue = [];
let lines = [];
let branchId = null;

const initial = (host) => host.querySelector('#reason').value === 'INITIAL_LOAD';

function linesHtml() {
    return lines.length ? lines.map((line, index) => `
        <tr data-index="${index}">
            <td>${escapeHtml(line.description)}</td>
            <td>${line.lot_label ? escapeHtml(line.lot_label) : '—'}</td>
            <td class="numeric">${line.quantity > 0 ? '+' : ''}${money(line.quantity, 0)}</td>
            <td><button type="button" class="btn-icon is-delete remove-line" data-tip="Quitar"
                        aria-label="Quitar">${rowIcon('trash')}</button></td>
        </tr>`).join('')
        : '<tr class="empty-row"><td colspan="4">Agrega las líneas del ajuste.</td></tr>';
}

async function paintLots(host) {
    const sku = host.querySelector('#adjust-sku').value;
    const select = host.querySelector('#adjust-lot');
    if (!sku || initial(host)) {
        select.innerHTML = '';
        return;
    }
    const lots = (await BillingService.lots(sku)).items;
    select.innerHTML = lots.map((lot) => `<option value="${escapeHtml(lot.lot_id)}">${
        escapeHtml(lot.lot_code || `Lote ${lot.lot_id}`)} — quedan ${money(lot.quantity_remaining, 0)}${
        lot.expiry_date ? ` · vence ${escapeHtml(lot.expiry_date)}` : ''}</option>`).join('');
}

function paintForm(host) {
    const first = initial(host);
    host.querySelectorAll('.initial-only').forEach((node) => { node.hidden = !first; });
    host.querySelector('#lot-field').hidden = first;
    host.querySelector('#defect-hint').hidden = host.querySelector('#reason').value !== 'DEFECT';
}

async function paintMovements(host) {
    const holder = host.querySelector('#movements');
    try {
        const page = await BillingService.listMovements({
            sku: host.querySelector('#card-sku').value || null,
            date_from: host.querySelector('#card-from').value || null,
            date_to: host.querySelector('#card-to').value || null
        });
        holder.innerHTML = page.items.length ? `<div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Fecha</th><th>Producto</th><th>Lote</th><th>Movimiento</th>
                       <th class="numeric">Unidades</th><th>Quién</th></tr></thead>
            <tbody>${page.items.map((move) => `
                <tr><td>${stamp(move.created_at)}</td><td>${escapeHtml(move.sku)}</td>
                    <td>${escapeHtml(move.lot_code || `Lote ${move.lot_id}`)}</td>
                    <td>${escapeHtml(MOVEMENT_LABELS[move.movement_type] || move.movement_type)}</td>
                    <td class="numeric">${move.quantity > 0 ? '+' : ''}${money(move.quantity, 0)}</td>
                    <td>${escapeHtml(move.created_by || '')}</td></tr>`).join('')}</tbody>
        </table></div>` : '<p class="muted small">Sin movimientos con ese filtro.</p>';
    } catch (error) {
        holder.innerHTML = `<p class="muted small">${
            escapeHtml(errorText(error, 'No se pudo leer el kárdex.'))}</p>`;
    }
}

/**
 * Paints the adjustments and the stock card, and wires them.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountInventory(host) {
    lines = [];
    const [products, branches] = await Promise.all([
        BillingService.listProducts({ only_active: true }), BillingService.listBranches()
    ]);
    catalogue = products.items;
    branchId = workingPoint(branches.items).branch?.id ?? null;
    const options = catalogue.map((product) => `<option value="${escapeHtml(product.sku)}">${
        escapeHtml(product.description)} — ${escapeHtml(product.sku)}</option>`).join('');
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Inventario</h1>
            <p class="muted">Ajustes a mano con su motivo, el producto fallado y el kárdex de
               cada producto.</p>
        </div></header>
        <section class="card">
            <h3>Ajuste de inventario</h3>
            <div class="field-row">
                <label class="field"><span>Motivo</span>
                    <select id="reason">${Object.entries(REASON_LABELS).map(([code, label]) =>
                        `<option value="${code}">${label}</option>`).join('')}</select></label>
                <label class="field" style="flex: 2 1 240px"><span>Observación</span>
                    <input type="text" id="adjust-note" maxlength="500"></label>
            </div>
            <p class="muted small" id="defect-hint" hidden>Producto fallado: agrega la unidad fallada
               que vuelve (+1) y sale por falla (−1) en su lote, y la nueva que se entrega (−1).
               No va al SIN ni mueve la caja.</p>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Producto</span>
                    <select id="adjust-sku">${options}</select></label>
                <label class="field" id="lot-field"><span>Lote</span><select id="adjust-lot"></select></label>
                <label class="field"><span>Unidades (+ entran, − salen)</span>
                    <input type="number" id="adjust-quantity" step="any"></label>
                <label class="field initial-only" hidden><span>Costo</span>
                    <input type="number" id="adjust-cost" min="0" step="any"></label>
                <label class="field initial-only" hidden><span>Precio</span>
                    <input type="number" id="adjust-price" min="0.01" step="any"></label>
                <label class="field initial-only" hidden><span>Vence</span>
                    <input type="date" id="adjust-expiry"></label>
                <button class="btn btn-secondary" id="add-line" data-btn-icon="plus">Agregar</button>
            </div>
            <div class="table-wrapper"><table class="data-table" data-no-pager>
                <thead><tr><th>Producto</th><th>Lote</th><th class="numeric">Unidades</th><th></th></tr></thead>
                <tbody id="adjust-lines">${linesHtml()}</tbody>
            </table></div>
            <button class="btn btn-save" id="save-adjustment" data-btn-icon="check">Registrar ajuste</button>
        </section>
        <section class="card">
            <h3>Kárdex</h3>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Producto</span>
                    <select id="card-sku"><option value="">Todos</option>${options}</select></label>
                <label class="field"><span>Desde</span>
                    <input type="date" id="card-from" value="${todayIso(-30)}"></label>
                <label class="field"><span>Hasta</span>
                    <input type="date" id="card-to" value="${todayIso()}"></label>
                <button class="btn btn-secondary" id="card-search" data-btn-icon="filter">Buscar</button>
            </div>
            <div id="movements"><p class="muted small">Cargando…</p></div>
        </section>`;

    paintForm(host);
    await paintLots(host);
    await paintMovements(host);

    host.querySelector('#reason').addEventListener('change', async () => {
        lines = [];
        host.querySelector('#adjust-lines').innerHTML = linesHtml();
        paintForm(host);
        await paintLots(host);
    });
    host.querySelector('#adjust-sku').addEventListener('change', () => paintLots(host));
    host.querySelector('#card-search').addEventListener('click', () => paintMovements(host));
    host.querySelector('#add-line').addEventListener('click', () => {
        const sku = host.querySelector('#adjust-sku').value;
        const product = catalogue.find((one) => one.sku === sku);
        const quantity = Number(host.querySelector('#adjust-quantity').value);
        if (!product || !quantity) {
            notify('Elige el producto y las unidades (nunca cero).', 'error');
            return;
        }
        const line = { sku, description: product.description, quantity };
        if (initial(host)) {
            line.unit_cost = Number(host.querySelector('#adjust-cost').value);
            line.sale_price = Number(host.querySelector('#adjust-price').value);
            line.expiry_date = host.querySelector('#adjust-expiry').value || null;
        } else {
            const lot = host.querySelector('#adjust-lot');
            if (!lot.value) {
                notify('Ese producto no tiene lotes para ajustar.', 'error');
                return;
            }
            line.lot_id = Number(lot.value);
            line.lot_label = lot.selectedOptions[0].textContent.split(' — ')[0];
        }
        lines.push(line);
        host.querySelector('#adjust-lines').innerHTML = linesHtml();
    });
    host.querySelector('#adjust-lines').addEventListener('click', (event) => {
        const button = event.target.closest('.remove-line');
        if (!button) return;
        lines.splice(Number(button.closest('tr').dataset.index), 1);
        host.querySelector('#adjust-lines').innerHTML = linesHtml();
    });
    host.querySelector('#save-adjustment').addEventListener('click', async (event) => {
        if (!lines.length || !branchId) {
            notify('Agrega al menos una línea.', 'error');
            return;
        }
        const done = setBusy(event.currentTarget, 'Registrando…');
        try {
            await BillingService.adjustInventory({
                branch_id: branchId,
                reason: host.querySelector('#reason').value,
                note: host.querySelector('#adjust-note').value.trim() || null,
                lines: lines.map(({ description, lot_label: _label, ...line }) => line)
            });
            notify('Ajuste registrado.', 'success');
            await mountInventory(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar el ajuste.'), 'error');
            done();
        }
    });
}
