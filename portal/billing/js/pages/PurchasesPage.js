/**
 * PurchasesPage — the purchase or receiving note.
 *
 * Each line creates a batch, and the batch carries the cost, the price and the
 * expiry. That is why the form asks for the four together: loading them later
 * would mean selling at a price nobody set.
 *
 * A delivery comes from a registered supplier, against one of its confirmed
 * orders or without one. Against an order it is paid as the order planned: on
 * the spot its voucher is paid now, with the supplier's invoice or receipt; on
 * credit its vouchers come into force once the order is fully received. A
 * delivery without an order is paid now or brings its own instalments.
 */
import {
    BillingService,
    PAYMENT_LABELS,
    SALE_PAYMENT_METHODS,
    errorText
} from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, shortDate, stamp, todayIso, rowIcon } from '../ui.js';

let catalogue = [];
let suppliers = [];
let orders = [];
let lines = [];
let installments = [];

const total = () => lines.reduce((sum, line) => sum + line.quantity * line.unit_cost, 0);

function renderLines(host) {
    const body = host.querySelector('#lines-body');
    body.innerHTML = lines.length ? lines.map((line, index) => `
        <tr data-index="${index}">
            <td>
                <strong>${escapeHtml(line.description)}</strong>
                <span class="muted">${escapeHtml(line.sku)}</span>
            </td>
            <td class="numeric">${money(line.quantity, 0)}</td>
            <td class="numeric">${money(line.unit_cost)}</td>
            <td class="numeric">${money(line.sale_price)}</td>
            <td>${line.lot_code ? escapeHtml(line.lot_code) : '<span class="muted">—</span>'}</td>
            <td>${line.expiry_date ? shortDate(line.expiry_date)
                                   : '<span class="muted">sin fecha</span>'}</td>
            <td class="numeric">${money(line.quantity * line.unit_cost)}
                <button type="button" class="btn-icon is-delete remove" data-tip="Quitar"
                        aria-label="Quitar">${rowIcon('trash')}</button></td>
        </tr>`).join('')
        : '<tr class="empty-row"><td colspan="7">Agrega los productos que llegaron.</td></tr>';
    host.querySelector('#total-cost').textContent = money(total());
    host.querySelector('#save').disabled = lines.length === 0;
}

/** The order chosen, if any. */
const chosenOrder = (host) => orders.find(
    (order) => order.order_id === host.querySelector('#order').value) || null;

/** The payment controls, as the order (or its absence) allows them. */
function renderPayment(host) {
    const order = chosenOrder(host);
    const holder = host.querySelector('#payment');
    if (order && order.on_credit) {
        holder.innerHTML = `<p class="muted small">La orden es a crédito: sus boletas entran en
            vigencia cuando la orden se reciba completa.</p>`;
        return;
    }
    const methods = SALE_PAYMENT_METHODS.map((method) =>
        `<option value="${method}">${PAYMENT_LABELS[method]}</option>`).join('');
    holder.innerHTML = `
        <div class="field-row">
            <label class="field"><span>Forma de pago</span>
                <select id="method">${methods}
                    ${order ? '' : '<option value="CREDIT">A crédito, en cuotas</option>'}
                </select></label>
        </div>
        <p class="muted small" id="payment-hint">Se paga ahora, desde tu caja abierta; en efectivo
           sale del cajón. Va con el número de factura o de recibo del proveedor.</p>
        <div id="installments" hidden></div>`;
}

function renderInstallments(host) {
    const holder = host.querySelector('#installments');
    holder.innerHTML = `
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Cuota</th><th>Vence</th><th class="numeric">Bs</th><th></th></tr></thead>
            <tbody>${installments.length ? installments.map((part, index) => `
                <tr data-index="${index}"><td>${index + 1}</td><td>${shortDate(part.due_date)}</td>
                    <td class="numeric">${money(part.amount)}</td>
                    <td><button type="button" class="btn-icon is-delete remove-part" data-tip="Quitar"
                                aria-label="Quitar">${rowIcon('trash')}</button></td></tr>`).join('')
                : '<tr class="empty-row"><td colspan="4">Las cuotas suman el costo total.</td></tr>'}
            </tbody>
        </table></div>
        <div class="field-row">
            <label class="field"><span>Vence</span><input type="date" id="part-date"></label>
            <label class="field"><span>Monto (Bs)</span>
                <input type="number" id="part-amount" min="0.01" step="0.01"></label>
            <button class="btn btn-secondary" id="add-part" data-btn-icon="plus">Agregar cuota</button>
        </div>`;
}

/** The confirmed orders of the supplier chosen. */
function renderOrders(host) {
    const supplierId = Number(host.querySelector('#supplier').value);
    const own = orders.filter((order) => order.supplier_id === supplierId);
    host.querySelector('#order').innerHTML = `<option value="">Sin orden</option>${
        own.map((order) => `<option value="${escapeHtml(order.order_id)}">${
            escapeHtml(order.number)} — entrega ${shortDate(order.delivery_date)}</option>`).join('')}`;
    renderPayment(host);
}

async function renderHistory(host) {
    const holder = host.querySelector('#history');
    try {
        const page = await BillingService.listPurchases({
            date_from: todayIso(-30), date_to: todayIso()
        });
        holder.innerHTML = page.items.length ? `
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Nota</th><th>Proveedor</th><th>Fecha</th><th>Pago</th>
                           <th class="numeric">Líneas</th><th class="numeric">Costo</th></tr></thead>
                <tbody>
                    ${page.items.map((note) => `
                        <tr>
                            <td><strong>${escapeHtml(note.number)}</strong>
                                ${note.invoice_number
                                    ? `<span class="muted">fact. ${
                                        escapeHtml(note.invoice_number)}</span>` : ''}</td>
                            <td>${escapeHtml(note.supplier_name)}</td>
                            <td>${stamp(note.created_at)}</td>
                            <td>${note.payment_method === 'CREDIT' ? 'A crédito'
                                : escapeHtml(PAYMENT_LABELS[note.payment_method] || '—')}</td>
                            <td class="numeric">${note.lines.length}</td>
                            <td class="numeric">${money(note.total_cost)}</td>
                        </tr>`).join('')}
                </tbody>
            </table></div>`
            : '<p class="muted small">No hubo recepciones en los últimos 30 días.</p>';
    } catch (error) {
        holder.innerHTML = `<p class="muted small">${
            escapeHtml(errorText(error, 'No se pudo leer el historial.'))}</p>`;
    }
}

/** What the backend receives for the delivery. */
function note(host) {
    const order = chosenOrder(host);
    const text = (id) => host.querySelector(`#${id}`).value.trim() || null;
    const method = order && order.on_credit ? 'CREDIT' : host.querySelector('#method').value;
    return {
        supplier_id: Number(host.querySelector('#supplier').value),
        purchase_order_id: order ? order.order_id : null,
        payment_method: method,
        installments: !order && method === 'CREDIT' ? installments : null,
        invoice_number: text('invoice_number'),
        invoice_date: host.querySelector('#invoice_date').value || null,
        receipt_number: text('receipt_number'),
        lines: lines.map(({ description, ...line }) => line)
    };
}

/**
 * Paints the receiving screen and makes it operable.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountPurchases(host) {
    lines = [];
    installments = [];
    [catalogue, suppliers, orders] = await Promise.all([
        BillingService.listProducts({ only_active: true }).then((page) => page.items),
        BillingService.listSuppliers().then((page) => page.items.filter((one) => one.is_active)),
        BillingService.listOrders({ status: 'CONFIRMED' }).then((page) => page.items)
    ]);
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Recepción</h1>
            <p class="muted">Lo que entregó el proveedor. Cada línea se convierte en un lote
               con su costo, su precio y su vencimiento.</p>
        </div></header>

        <section class="card">
            <h3>Datos de la entrega</h3>
            ${suppliers.length ? '' : `<p class="muted small">Todavía no hay proveedores
                registrados: regístralos con su NIT en el Catálogo.</p>`}
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Proveedor</span>
                    <select id="supplier">${suppliers.map((supplier) =>
                        `<option value="${supplier.id}">${escapeHtml(supplier.name)} — NIT ${
                            escapeHtml(supplier.document)}</option>`).join('')}</select></label>
                <label class="field" style="flex: 2 1 240px"><span>Orden de compra</span>
                    <select id="order"></select></label>
            </div>
            <div class="field-row">
                <label class="field"><span>N.º de factura</span>
                    <input type="text" id="invoice_number" maxlength="40"></label>
                <label class="field"><span>Fecha de factura</span>
                    <input type="date" id="invoice_date"></label>
                <label class="field"><span>N.º de recibo (sin factura)</span>
                    <input type="text" id="receipt_number" maxlength="60"></label>
            </div>
            <div id="payment"></div>
        </section>

        <section class="card">
            <h3>Productos recibidos</h3>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Producto</span>
                    <select id="sku"></select></label>
                <label class="field"><span>Cantidad</span>
                    <input type="number" id="quantity" min="0.01" step="any"></label>
                <label class="field"><span>Costo unitario</span>
                    <input type="number" id="unit_cost" min="0" step="any"></label>
                <label class="field"><span>Precio de venta</span>
                    <input type="number" id="sale_price" min="0.01" step="any"></label>
                <label class="field"><span>Lote</span>
                    <input type="text" id="lot_code" maxlength="60"></label>
                <label class="field"><span>Vence</span>
                    <input type="date" id="expiry_date"></label>
                <button class="btn btn-secondary" id="add" data-btn-icon="plus">Agregar</button>
            </div>

            <div class="table-wrapper">
                <table class="data-table" data-no-pager>
                    <thead>
                        <tr><th>Producto</th><th class="numeric">Cantidad</th>
                            <th class="numeric">Costo</th><th class="numeric">Precio</th>
                            <th>Lote</th><th>Vence</th><th class="numeric">Importe</th></tr>
                    </thead>
                    <tbody id="lines-body"></tbody>
                </table>
            </div>

            <div class="totals" style="margin-top: 1rem">
                <div class="grand"><span>Costo total Bs</span><strong id="total-cost">0,00</strong></div>
            </div>
            <button class="btn btn-save" id="save" data-btn-icon="check" disabled>Registrar recepción</button>
        </section>

        <section class="card">
            <h3>Últimas recepciones</h3>
            <div id="history"><p class="muted small">Cargando…</p></div>
        </section>`;

    host.querySelector('#sku').innerHTML = catalogue.length
        ? catalogue.map((product) => `<option value="${escapeHtml(product.sku)}">${
            escapeHtml(product.description)} — ${escapeHtml(product.sku)}</option>`).join('')
        : '<option value="">Registra un producto primero</option>';

    renderOrders(host);
    renderLines(host);
    await renderHistory(host);

    host.querySelector('#supplier').addEventListener('change', () => renderOrders(host));
    host.querySelector('#order').addEventListener('change', () => {
        renderPayment(host);
        const order = chosenOrder(host);
        // What the order still waits for, ready to be completed with cost, price and expiry.
        if (order) {
            host.querySelector('#sku').innerHTML = order.lines.filter((line) => line.pending > 0)
                .map((line) => `<option value="${escapeHtml(line.sku)}">${
                    escapeHtml(line.description)} — faltan ${money(line.pending, 0)}</option>`)
                .join('');
        }
    });
    host.querySelector('#payment').addEventListener('change', (event) => {
        if (event.target.id !== 'method') return;
        const credit = event.target.value === 'CREDIT';
        host.querySelector('#installments').hidden = !credit;
        host.querySelector('#payment-hint').hidden = credit;
        if (credit) renderInstallments(host);
    });
    host.querySelector('#payment').addEventListener('click', (event) => {
        const button = event.target.closest('button');
        if (!button) return;
        if (button.id === 'add-part') {
            const dueDate = host.querySelector('#part-date').value;
            const amount = Number(host.querySelector('#part-amount').value);
            if (!dueDate || !(amount > 0)) {
                notify('Escribe el vencimiento y el monto de la cuota.', 'error');
                return;
            }
            installments.push({ due_date: dueDate, amount });
            installments.sort((first, second) => first.due_date.localeCompare(second.due_date));
        } else if (button.classList.contains('remove-part')) {
            installments.splice(Number(button.closest('tr').dataset.index), 1);
        }
        renderInstallments(host);
    });

    host.querySelector('#add').addEventListener('click', () => {
        const sku = host.querySelector('#sku').value;
        const product = catalogue.find((one) => one.sku === sku);
        const quantity = Number(host.querySelector('#quantity').value);
        const unitCost = Number(host.querySelector('#unit_cost').value);
        const salePrice = Number(host.querySelector('#sale_price').value);

        if (!product || !(quantity > 0) || !(salePrice > 0) || unitCost < 0) {
            notify('Faltan cantidad, costo o precio de venta.', 'error');
            return;
        }
        lines.push({
            sku, description: product.description, quantity,
            unit_cost: unitCost, sale_price: salePrice,
            lot_code: host.querySelector('#lot_code').value.trim() || null,
            expiry_date: host.querySelector('#expiry_date').value || null
        });
        ['quantity', 'unit_cost', 'sale_price', 'lot_code', 'expiry_date']
            .forEach((id) => { host.querySelector(`#${id}`).value = ''; });
        renderLines(host);
    });

    host.querySelector('#lines-body').addEventListener('click', (event) => {
        const button = event.target.closest('.remove');
        if (!button) return;
        lines.splice(Number(button.closest('tr').dataset.index), 1);
        renderLines(host);
    });

    host.querySelector('#save').addEventListener('click', async (event) => {
        if (!suppliers.length) {
            notify('Registra el proveedor con su NIT antes de recibir.', 'error');
            return;
        }
        const done = setBusy(event.currentTarget, 'Registrando…');
        try {
            const received = await BillingService.receivePurchase(note(host));
            notify(`Recepción ${received.number} registrada: ${received.lines.length} lote(s).`,
                   'success');
            await mountPurchases(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar la recepción.'), 'error');
            done();
        }
    });
}
