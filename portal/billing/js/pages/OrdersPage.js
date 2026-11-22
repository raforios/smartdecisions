/**
 * OrdersPage — the shop's purchase orders.
 *
 * An order is a shopping list for one supplier: it is born by itself when a
 * product falls to its minimum, or by hand with any product of the catalogue,
 * and is adjusted until it is agreed with the supplier. Then it gets the
 * delivery date and the payment plan — one payment on delivery, or
 * instalments on credit — and is confirmed: each planned payment becomes a
 * payment voucher. It is received in parts and closes once everything arrived.
 */
import {
    BillingService,
    VOUCHER_LABELS,
    errorText
} from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, shortDate, rowIcon } from '../ui.js';

const STATUS_LABELS = {
    DRAFT: 'Borrador', CONFIRMED: 'Confirmada', CLOSED: 'Recibida', CANCELLED: 'Anulada'
};
const STATUS_BADGES = {
    DRAFT: 'badge-warn', CONFIRMED: 'badge-ok', CLOSED: 'badge-muted', CANCELLED: 'badge-muted'
};

let catalogue = [];
let suppliers = [];
let draft = null;

const emptyDraft = () => ({
    order_id: null, supplier_id: null, notes: '', lines: [], delivery_date: '',
    on_credit: false, payments: []
});

/** An order as the form edits it. */
function fromOrder(order) {
    return {
        order_id: order.order_id,
        supplier_id: order.supplier_id,
        notes: order.notes || '',
        lines: order.lines.map((line) => ({
            sku: line.sku, description: line.description, quantity: line.quantity,
            expected_unit_cost: line.expected_unit_cost
        })),
        delivery_date: order.delivery_date || '',
        on_credit: order.on_credit,
        payments: order.vouchers.map((voucher) => ({
            due_date: voucher.due_date, amount: voucher.amount
        }))
    };
}

/** What the order is expected to cost, from the costs it was given. */
const expected = () => draft.lines.reduce(
    (sum, line) => sum + line.quantity * (line.expected_unit_cost || 0), 0);

function linesHtml() {
    return draft.lines.length ? draft.lines.map((line, index) => `
        <tr data-index="${index}">
            <td><strong>${escapeHtml(line.description)}</strong>
                <span class="muted">${escapeHtml(line.sku)}</span></td>
            <td class="numeric">${money(line.quantity, 0)}</td>
            <td class="numeric">${line.expected_unit_cost === null
                || line.expected_unit_cost === undefined ? '—' : money(line.expected_unit_cost)}</td>
            <td><button type="button" class="btn-icon is-delete remove-line" data-tip="Quitar"
                        aria-label="Quitar">${rowIcon('trash')}</button></td>
        </tr>`).join('')
        : '<tr class="empty-row"><td colspan="4">Agrega los productos a pedir.</td></tr>';
}

function paymentsHtml() {
    if (!draft.on_credit) {
        return `<p class="muted small">Al contado: un solo pago el día de la entrega, por
            <strong>Bs ${money(expected())}</strong> según los costos esperados (se ajusta a lo que
            llegue al recibir).</p>`;
    }
    return `
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Cuota</th><th>Vence</th><th class="numeric">Bs</th><th></th></tr></thead>
            <tbody>${draft.payments.length ? draft.payments.map((part, index) => `
                <tr data-index="${index}"><td>${index + 1}</td><td>${shortDate(part.due_date)}</td>
                    <td class="numeric">${money(part.amount)}</td>
                    <td><button type="button" class="btn-icon is-delete remove-payment"
                                data-tip="Quitar" aria-label="Quitar">${rowIcon('trash')}</button></td>
                </tr>`).join('')
                : '<tr class="empty-row"><td colspan="4">Agrega las cuotas acordadas.</td></tr>'}
            </tbody>
        </table></div>
        <div class="field-row">
            <label class="field"><span>Vence</span><input type="date" id="part-date"></label>
            <label class="field"><span>Monto (Bs)</span>
                <input type="number" id="part-amount" min="0.01" step="0.01"></label>
            <button class="btn btn-secondary" id="add-part" data-btn-icon="plus">Agregar cuota</button>
        </div>`;
}

/** The plan the backend receives: on the spot, one payment on delivery. */
function plan() {
    if (!draft.delivery_date) return draft.on_credit ? draft.payments : [];
    if (draft.on_credit) return draft.payments;
    const amount = Math.round(expected() * 100) / 100;
    return amount > 0 ? [{ due_date: draft.delivery_date, amount }] : [];
}

function formHtml() {
    return `
        <section class="card">
            <h3>${draft.order_id ? 'Borrador de la orden' : 'Orden nueva'}</h3>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Proveedor</span>
                    <select id="order-supplier">
                        <option value="">Todavía sin proveedor</option>
                        ${suppliers.map((supplier) => `<option value="${supplier.id}"
                            ${draft.supplier_id === supplier.id ? 'selected' : ''}>${
                            escapeHtml(supplier.name)}</option>`).join('')}
                    </select></label>
                <label class="field"><span>Entrega acordada</span>
                    <input type="date" id="order-delivery" value="${escapeHtml(draft.delivery_date)}"></label>
                <label class="field"><span>Pago</span>
                    <select id="order-credit">
                        <option value="false" ${draft.on_credit ? '' : 'selected'}>Al contado</option>
                        <option value="true" ${draft.on_credit ? 'selected' : ''}>A crédito, en cuotas</option>
                    </select></label>
            </div>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Producto</span>
                    <select id="order-sku">${catalogue.map((product) => `
                        <option value="${escapeHtml(product.sku)}">${escapeHtml(product.description)}
                            — ${escapeHtml(product.sku)}</option>`).join('')}</select></label>
                <label class="field"><span>Cantidad</span>
                    <input type="number" id="order-quantity" min="0.01" step="any"></label>
                <label class="field"><span>Costo esperado</span>
                    <input type="number" id="order-cost" min="0" step="any"></label>
                <button class="btn btn-secondary" id="add-line" data-btn-icon="plus">Agregar</button>
            </div>
            <div class="table-wrapper"><table class="data-table" data-no-pager>
                <thead><tr><th>Producto</th><th class="numeric">Cantidad</th>
                           <th class="numeric">Costo esperado</th><th></th></tr></thead>
                <tbody id="order-lines">${linesHtml()}</tbody>
            </table></div>
            <h4>Plan de pagos</h4>
            <div id="order-payments">${paymentsHtml()}</div>
            <label class="field"><span>Notas</span>
                <input type="text" id="order-notes" maxlength="500" value="${escapeHtml(draft.notes)}"></label>
            <div class="form-actions">
                <button class="btn btn-save" id="save-order" data-btn-icon="check">Guardar borrador</button>
                ${draft.order_id ? `<button class="btn btn-primary" id="confirm-order"
                    data-btn-icon="check">Confirmar con el proveedor</button>` : ''}
                <button class="btn btn-cancel" id="new-order" data-btn-icon="close">Descartar cambios</button>
            </div>
        </section>`;
}

function ordersHtml(orders) {
    if (!orders.length) return '<p class="muted small">No hay órdenes de compra.</p>';
    return `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Orden</th><th>Proveedor</th><th>Estado</th><th>Entrega</th>
                   <th>Pago</th><th class="numeric">Pendiente</th><th></th></tr></thead>
        <tbody>${orders.map((order) => `
            <tr data-id="${escapeHtml(order.order_id)}" data-status="${order.status}">
                <td><strong>${escapeHtml(order.number)}</strong>
                    ${order.origin === 'AUTOMATIC' ? '<span class="muted">por stock mínimo</span>' : ''}</td>
                <td>${escapeHtml(order.supplier_name || '—')}</td>
                <td><span class="badge ${STATUS_BADGES[order.status]}">${STATUS_LABELS[order.status]}</span></td>
                <td>${order.delivery_date ? shortDate(order.delivery_date) : '—'}</td>
                <td>${order.payable_id ? (order.on_credit ? 'A crédito' : 'Al contado') : '—'}</td>
                <td class="numeric">${money(order.lines.reduce((sum, line) => sum + line.pending, 0), 0)}</td>
                <td>
                    ${order.status === 'DRAFT' ? `<button type="button" class="btn-icon edit-order"
                        data-tip="Editar" aria-label="Editar">${rowIcon('edit')}</button>` : ''}
                    ${order.status !== 'DRAFT' ? `<button type="button" class="btn-icon view-order"
                        data-tip="Ver" aria-label="Ver">${rowIcon('eye')}</button>` : ''}
                    ${['DRAFT', 'CONFIRMED'].includes(order.status) ? `<button type="button"
                        class="btn-icon is-delete cancel-order" data-tip="Anular" aria-label="Anular">${
                        rowIcon('close')}</button>` : ''}
                </td>
            </tr>`).join('')}</tbody>
    </table></div>`;
}

function orderDetailHtml(order) {
    return `<section class="card">
        <h3>Orden ${escapeHtml(order.number)} — ${escapeHtml(order.supplier_name || '')}</h3>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Producto</th><th class="numeric">Pedido</th>
                       <th class="numeric">Recibido</th><th class="numeric">Pendiente</th></tr></thead>
            <tbody>${order.lines.map((line) => `
                <tr><td>${escapeHtml(line.description)}</td>
                    <td class="numeric">${money(line.quantity, 0)}</td>
                    <td class="numeric">${money(line.received, 0)}</td>
                    <td class="numeric">${money(line.pending, 0)}</td></tr>`).join('')}</tbody>
        </table></div>
        <h4>Boletas de pago</h4>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Boleta</th><th>Vence</th><th>Estado</th><th>Comprobante</th>
                       <th class="numeric">Bs</th></tr></thead>
            <tbody>${order.vouchers.map((voucher) => `
                <tr><td>${voucher.number}</td><td>${shortDate(voucher.due_date)}</td>
                    <td>${escapeHtml(VOUCHER_LABELS[voucher.status] || voucher.status)}</td>
                    <td>${escapeHtml(voucher.document_number || '—')}</td>
                    <td class="numeric">${money(voucher.amount)}</td></tr>`).join('')}</tbody>
        </table></div>
    </section>`;
}

async function refreshList(host) {
    const status = host.querySelector('#order-filter').value || null;
    const { items } = await BillingService.listOrders({ status });
    host.querySelector('#orders').innerHTML = ordersHtml(items);
}

function paintForm(host) {
    host.querySelector('#order-form').innerHTML = formHtml();
}

/** The body the backend receives for a draft. */
function body() {
    return {
        supplier_id: draft.supplier_id,
        notes: draft.notes || null,
        lines: draft.lines.map((line) => ({
            sku: line.sku, quantity: line.quantity,
            expected_unit_cost: line.expected_unit_cost ?? null
        })),
        delivery_date: draft.delivery_date || null,
        on_credit: draft.on_credit,
        payments: plan()
    };
}

function wireForm(host) {
    const form = host.querySelector('#order-form');
    // Assigned, not added: the form repaints into the same holder.
    form.onchange = (event) => {
        const { id } = event.target;
        if (id === 'order-supplier') draft.supplier_id = Number(event.target.value) || null;
        if (id === 'order-delivery') draft.delivery_date = event.target.value;
        if (id === 'order-notes') draft.notes = event.target.value;
        if (id === 'order-credit') {
            draft.on_credit = event.target.value === 'true';
            form.querySelector('#order-payments').innerHTML = paymentsHtml();
        }
    };
    form.onclick = async (event) => {
        const target = event.target.closest('button');
        if (!target) return;
        if (target.id === 'add-line') {
            const sku = form.querySelector('#order-sku').value;
            const product = catalogue.find((one) => one.sku === sku);
            const quantity = Number(form.querySelector('#order-quantity').value);
            const cost = form.querySelector('#order-cost').value;
            if (!product || !(quantity > 0)) {
                notify('Elige el producto y la cantidad.', 'error');
                return;
            }
            if (draft.lines.some((line) => line.sku === sku)) {
                notify('Ese producto ya está en la orden.', 'error');
                return;
            }
            draft.lines.push({ sku, description: product.description, quantity,
                               expected_unit_cost: cost === '' ? null : Number(cost) });
            paintForm(host);
        } else if (target.classList.contains('remove-line')) {
            draft.lines.splice(Number(target.closest('tr').dataset.index), 1);
            paintForm(host);
        } else if (target.id === 'add-part') {
            const dueDate = form.querySelector('#part-date').value;
            const amount = Number(form.querySelector('#part-amount').value);
            if (!dueDate || !(amount > 0)) {
                notify('Escribe el vencimiento y el monto de la cuota.', 'error');
                return;
            }
            draft.payments.push({ due_date: dueDate, amount });
            draft.payments.sort((first, second) => first.due_date.localeCompare(second.due_date));
            form.querySelector('#order-payments').innerHTML = paymentsHtml();
        } else if (target.classList.contains('remove-payment')) {
            draft.payments.splice(Number(target.closest('tr').dataset.index), 1);
            form.querySelector('#order-payments').innerHTML = paymentsHtml();
        } else if (target.id === 'new-order') {
            draft = emptyDraft();
            paintForm(host);
        } else if (target.id === 'save-order' || target.id === 'confirm-order') {
            await save(host, target, target.id === 'confirm-order');
        }
    };
}

async function save(host, button, confirm) {
    if (!draft.lines.length) {
        notify('La orden necesita al menos un producto.', 'error');
        return;
    }
    const done = setBusy(button, confirm ? 'Confirmando…' : 'Guardando…');
    try {
        const saved = draft.order_id
            ? await BillingService.updateOrder(draft.order_id, body())
            : await BillingService.createOrder(body());
        if (confirm) {
            await BillingService.confirmOrder(saved.order_id);
            notify(`Orden ${saved.number} confirmada: sus boletas de pago quedaron programadas.`,
                   'success');
            draft = emptyDraft();
        } else {
            notify(`Borrador ${saved.number} guardado.`, 'success');
            draft = fromOrder(saved);
        }
        paintForm(host);
        await refreshList(host);
    } catch (error) {
        notify(errorText(error, 'No se pudo guardar la orden.'), 'error');
        done();
    }
}

/**
 * Paints the purchase orders and wires them.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountOrders(host) {
    [catalogue, suppliers] = await Promise.all([
        BillingService.listProducts({ only_active: true }).then((page) => page.items),
        BillingService.listSuppliers().then((page) => page.items.filter((one) => one.is_active))
    ]);
    draft = emptyDraft();
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Órdenes de compra</h1>
            <p class="muted">Una lista de compras por proveedor: los productos en su mínimo
               llegan solos y puedes agregar cualquier otro. Al acordarla con el proveedor,
               completa la entrega y el plan de pagos y confírmala.</p>
        </div></header>
        <div id="order-form"></div>
        <section class="card">
            <div class="field-row">
                <h3 style="flex: 1">Órdenes</h3>
                <label class="field"><span>Estado</span>
                    <select id="order-filter">
                        <option value="">Todas</option>
                        ${Object.entries(STATUS_LABELS).map(([code, label]) =>
                            `<option value="${code}">${label}</option>`).join('')}
                    </select></label>
            </div>
            <div id="orders"><p class="muted small">Cargando…</p></div>
        </section>
        <div id="order-detail"></div>`;
    paintForm(host);
    wireForm(host);
    await refreshList(host);

    host.querySelector('#order-filter').addEventListener('change', () => refreshList(host));
    host.querySelector('#orders').addEventListener('click', async (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        const { id } = row.dataset;
        try {
            if (event.target.closest('.edit-order')) {
                draft = fromOrder(await BillingService.getOrder(id));
                paintForm(host);
                host.querySelector('#order-form').scrollIntoView({ behavior: 'smooth' });
            } else if (event.target.closest('.view-order')) {
                host.querySelector('#order-detail').innerHTML =
                    orderDetailHtml(await BillingService.getOrder(id));
            } else if (event.target.closest('.cancel-order')) {
                await BillingService.cancelOrder(id);
                notify('Orden anulada.', 'success');
                await refreshList(host);
            }
        } catch (error) {
            notify(errorText(error, 'No se pudo completar la acción.'), 'error');
        }
    });
}
