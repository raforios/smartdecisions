/**
 * CashPage — the till of whoever is at the counter.
 *
 * Opening is the day's checkpoint: the payment vouchers of the purchases due
 * today or earlier are shown first, and while one is still due no till opens;
 * a manager takes it out for the day, to leave its cash or pay it another way.
 * During the shift the till pays those vouchers with the supplier's invoice or
 * receipt and records what the shop spends to keep running, each expense with
 * its type. Closing counts again; the vouchers taken out and not paid go back
 * to due when the last till closes, and the screen says which.
 *
 * Only cash is counted: transfers, wallets and cards are shown to reconcile
 * them with the bank and the POS.
 */
import { hasRole } from '../../common/js/session/auth.js';
import {
    BillingService,
    PAYMENT_LABELS,
    SALE_PAYMENT_METHODS,
    VOUCHER_LABELS,
    currentTillOrNull,
    errorText
} from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, shortDate, stamp, rowIcon } from '../ui.js';

/** The initial note, according to the difference. The user completes it. */
export function differenceNote(difference) {
    if (Math.abs(difference) < 0.005) return 'Sin diferencia.';
    return difference < 0
        ? `Faltan Bs ${money(-difference)}.`
        : `Sobran Bs ${money(difference)}.`;
}

const methodRows = (rows, empty) => (rows.length
    ? rows.map((row) => `
        <tr><td>${escapeHtml(PAYMENT_LABELS[row.payment_method] || row.payment_method)}</td>
            <td class="numeric">${row.count}</td>
            <td class="numeric">${money(row.total)}</td></tr>`).join('')
    : `<tr><td colspan="3" class="muted">${empty}</td></tr>`);

/** The count of a till: income by method, what left it and the expected amount. */
export function tillSummaryHtml(till) {
    const expenses = till.expenses.length
        ? till.expenses.map((row) => `
            <tr><td>${escapeHtml(row.category_name)}</td>
                <td class="numeric">${row.count}</td>
                <td class="numeric">${money(row.total)}</td></tr>`).join('')
        : '<tr><td colspan="3" class="muted">Sin egresos en efectivo.</td></tr>';
    const outgoing = till.expenses_total + till.supplier_payments_total + till.refunds_total;

    return `
        <div class="sd-grid sd-grid-quarters">
            <div class="sd-stat"><p class="sd-stat-label">Efectivo inicial</p>
                <p class="sd-stat-value">Bs ${money(till.opening_cash)}</p>
                <p class="sd-stat-other">Abierta ${stamp(till.opened_at)}</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Ventas del turno</p>
                <p class="sd-stat-value">Bs ${money(till.income_total)}</p>
                <p class="sd-stat-other">todos los medios de pago</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Salidas en efectivo</p>
                <p class="sd-stat-value">Bs ${money(outgoing)}</p>
                <p class="sd-stat-other">egresos, pagos a proveedores y devoluciones</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Efectivo esperado</p>
                <p class="sd-stat-value">Bs ${money(till.expected_cash)}</p>
                <p class="sd-stat-other">inicial + entradas − salidas en efectivo</p></div>
        </div>
        <div class="sd-grid sd-grid-half">
            <section class="card">
                <h3>Ingresos por medio de pago</h3>
                <p class="muted small">Transferencias, billeteras y tarjetas no están en el cajón:
                   se concilian con el banco y el POS.</p>
                <div class="table-wrapper"><table class="data-table">
                    <thead><tr><th>Medio</th><th class="numeric">Ventas</th>
                               <th class="numeric">Bs</th></tr></thead>
                    <tbody>${methodRows(till.income, 'Sin ventas en este turno.')}</tbody>
                </table></div>
                ${till.modified_sales.length ? `
                    <h4>Sobrante de ventas modificadas</h4>
                    <p class="muted small">La diferencia de los cambios hechos en esta caja; la
                       venta original sigue en la caja de su día.</p>
                    <div class="table-wrapper"><table class="data-table">
                        <thead><tr><th>Medio</th><th class="numeric">Cambios</th>
                                   <th class="numeric">Bs</th></tr></thead>
                        <tbody>${methodRows(till.modified_sales, '')}</tbody>
                    </table></div>` : ''}
                ${till.collections.length ? `
                    <h4>Cobros de ventas a crédito</h4>
                    <div class="table-wrapper"><table class="data-table">
                        <thead><tr><th>Medio</th><th class="numeric">Cobros</th>
                                   <th class="numeric">Bs</th></tr></thead>
                        <tbody>${methodRows(till.collections, '')}</tbody>
                    </table></div>` : ''}
            </section>
            <section class="card">
                <h3>Egresos en efectivo por tipo</h3>
                <div class="table-wrapper"><table class="data-table">
                    <thead><tr><th>Tipo</th><th class="numeric">Cantidad</th>
                               <th class="numeric">Bs</th></tr></thead>
                    <tbody>${expenses}</tbody>
                </table></div>
                <p class="muted small">
                    Pagos a proveedores en efectivo: <strong>Bs ${money(till.supplier_payments_total)}</strong>
                    · devoluciones al cliente: <strong>Bs ${money(till.refunds_total)}</strong>.
                </p>
            </section>
        </div>`;
}

/** The vouchers due today or earlier, with what each user may do with them. */
function vouchersHtml(due, { canPay }) {
    if (!due.items.length) return '<p class="muted small">No hay boletas de pago vencidas.</p>';
    const manager = hasRole('ADMIN', 'MANAGER');
    return `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Proveedor</th><th>Boleta</th><th>Vence</th><th>Estado</th>
                   <th class="numeric">Bs</th><th></th></tr></thead>
        <tbody>${due.items.map((row) => `
            <tr>
                <td>${escapeHtml(row.supplier_name || '—')}</td>
                <td>${escapeHtml(row.payable_id)}-${row.number}</td>
                <td>${shortDate(row.due_date)}${row.overdue ? ' <span class="badge badge-danger">Vencida</span>' : ''}</td>
                <td><span class="badge ${row.status === 'DUE' ? 'badge-warn' : 'badge-muted'}">${
                    escapeHtml(VOUCHER_LABELS[row.status] || row.status)}</span></td>
                <td class="numeric">${money(row.amount)}</td>
                <td>
                    ${row.status === 'DUE' && manager ? `<button type="button" class="btn-icon take-out"
                        data-tip="Pago externo" aria-label="Pago externo"
                        data-payable="${escapeHtml(row.payable_id)}" data-number="${row.number}">${
                        rowIcon('flag')}</button>` : ''}
                    ${canPay ? `<button type="button" class="btn-icon pay-voucher"
                        data-tip="Pagar" aria-label="Pagar"
                        data-payable="${escapeHtml(row.payable_id)}" data-number="${row.number}"
                        data-amount="${row.amount}">${rowIcon('check')}</button>` : ''}
                </td>
            </tr>`).join('')}</tbody>
    </table></div>
    <div id="voucher-pay" hidden>
        <h4>Pagar la boleta <span id="voucher-name"></span></h4>
        <div class="field-row">
            <label class="field"><span>Forma de pago</span>
                <select id="voucher-method">${SALE_PAYMENT_METHODS.map((method) =>
                    `<option value="${method}">${PAYMENT_LABELS[method]}</option>`).join('')}
                </select></label>
            <label class="field"><span>N.º de factura o recibo</span>
                <input type="text" id="voucher-document" maxlength="60"></label>
        </div>
        <div class="form-actions">
            <button class="btn btn-save" id="voucher-confirm" data-btn-icon="check">Pagar y cerrar la boleta</button>
            <button class="btn btn-cancel" id="voucher-cancel" data-btn-icon="close">Cancelar</button>
        </div>
    </div>`;
}

/** Wires the voucher table: take one out for the day, or pay it. */
function wireVouchers(holder, reload) {
    let chosen = null;
    holder.addEventListener('click', async (event) => {
        const takeOut = event.target.closest('.take-out');
        const pay = event.target.closest('.pay-voucher');
        if (takeOut) {
            try {
                await BillingService.takeOutVoucher(takeOut.dataset.payable,
                                                    Number(takeOut.dataset.number));
                notify('La boleta pasó a pago externo por hoy.', 'success');
                await reload();
            } catch (error) {
                notify(errorText(error, 'No se pudo pasar la boleta a pago externo.'), 'error');
            }
        } else if (pay) {
            chosen = { payable: pay.dataset.payable, number: Number(pay.dataset.number) };
            holder.querySelector('#voucher-name').textContent =
                `${chosen.payable}-${chosen.number} (Bs ${money(Number(pay.dataset.amount))})`;
            holder.querySelector('#voucher-pay').hidden = false;
        } else if (event.target.closest('#voucher-cancel')) {
            holder.querySelector('#voucher-pay').hidden = true;
        } else if (event.target.closest('#voucher-confirm') && chosen) {
            const button = event.target.closest('#voucher-confirm');
            const documentNumber = holder.querySelector('#voucher-document').value.trim();
            if (!documentNumber) {
                notify('Escribe el número de factura o recibo del proveedor.', 'error');
                return;
            }
            const done = setBusy(button, 'Pagando…');
            try {
                await BillingService.payVoucher(chosen.payable, chosen.number, {
                    payment_method: holder.querySelector('#voucher-method').value,
                    document_number: documentNumber
                });
                notify('Boleta pagada y cerrada.', 'success');
                await reload();
            } catch (error) {
                notify(errorText(error, 'No se pudo pagar la boleta.'), 'error');
                done();
            }
        }
    });
}

/**
 * Closing form: counted cash, live difference and prefilled note. Used by the
 * user's own till and by the manager's screen.
 *
 * @param {HTMLElement} holder Where it is painted.
 * @param {object} till The open till.
 * @param {{noteRequired: boolean, onClosed: Function}} options
 */
export function mountCloseForm(holder, till, { noteRequired, onClosed }) {
    holder.innerHTML = `
        <section class="card">
            <h3>Cierre de caja</h3>
            <p class="muted small">Cuenta el efectivo del cajón. La observación se
               completa sola con la diferencia; agrega lo que haga falta.</p>
            <div class="field-row">
                <label class="field"><span>Efectivo contado (Bs)</span>
                    <input type="number" id="counted" min="0" step="0.01"></label>
                <div class="field"><span>Diferencia</span>
                    <strong id="difference">—</strong></div>
            </div>
            <label class="field"><span>Observación${noteRequired ? ' (obligatoria)' : ''}</span>
                <textarea id="close-note" maxlength="500" rows="2"></textarea></label>
            <button class="btn btn-save" id="close-till" data-btn-icon="lock" disabled>Cerrar caja</button>
        </section>`;

    const counted = holder.querySelector('#counted');
    const note = holder.querySelector('#close-note');
    const button = holder.querySelector('#close-till');
    let prefilled = '';

    counted.addEventListener('input', () => {
        const value = counted.value === '' ? null : Number(counted.value);
        button.disabled = value === null;
        if (value === null) return;
        const difference = value - till.expected_cash;
        holder.querySelector('#difference').textContent =
            `Bs ${money(difference)} — ${differenceNote(difference)}`;
        // The note is replaced while it is still the prefilled one; if the
        // user already wrote, their text is kept and only the beginning changes.
        const next = differenceNote(difference);
        note.value = note.value.startsWith(prefilled)
            ? next + note.value.slice(prefilled.length)
            : note.value;
        prefilled = next;
    });

    button.addEventListener('click', async () => {
        if (noteRequired && note.value.trim() === prefilled.trim()) {
            notify('Explica por qué cierras la caja de otra persona.', 'error');
            return;
        }
        const done = setBusy(button, 'Cerrando…');
        try {
            const closed = await BillingService.closeTill(till.session_id, {
                counted_cash: Number(counted.value),
                note: note.value.trim() || null
            });
            notify(`Caja cerrada. Diferencia Bs ${money(closed.difference)}.`, 'success');
            if (closed.vouchers_back_due.length) {
                notify(`${closed.vouchers_back_due.length} boleta(s) en pago externo no se pagaron: `
                    + 'vuelven a por pagar y mañana impedirán abrir la caja.', 'info');
            }
            await onClosed(closed);
        } catch (error) {
            notify(errorText(error, 'No se pudo cerrar la caja.'), 'error');
            done();
        }
    });
}

async function mountOpenForm(host) {
    const due = await BillingService.dueVouchers();
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Caja</h1>
            <p class="muted">Para vender, abre tu caja con el efectivo que hay en el cajón.</p>
        </div></header>
        <section class="card">
            <h3>Pagos a proveedores para hoy</h3>
            ${due.items.length ? `<p class="muted small">Programado para hoy y vencido:
                <strong>Bs ${money(due.total)}</strong>.
                ${due.blocking ? ' Mientras haya boletas por pagar, la caja no se abre: el '
                    + 'administrador las pasa a pago externo (deja el efectivo o paga por otro medio).'
                    : ''}</p>` : ''}
            <div id="vouchers">${vouchersHtml(due, { canPay: false })}</div>
        </section>
        <section class="card">
            <div class="field-row">
                <label class="field"><span>Efectivo inicial (Bs)</span>
                    <input type="number" id="opening" min="0" step="0.01" value="0"></label>
            </div>
            <button class="btn btn-primary" id="open-till" data-btn-icon="power"
                    ${due.blocking ? 'disabled' : ''}>Abrir caja</button>
        </section>`;
    wireVouchers(host.querySelector('#vouchers'), () => mountCash(host));
    host.querySelector('#open-till').addEventListener('click', async (event) => {
        const done = setBusy(event.currentTarget, 'Abriendo…');
        try {
            await BillingService.openTill(Number(host.querySelector('#opening').value || 0));
            notify('Caja abierta.', 'success');
            await mountCash(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo abrir la caja.'), 'error');
            done();
        }
    });
}

function movementsHtml(till) {
    if (!till.movements.length) return '<p class="muted small">Sin egresos en este turno.</p>';
    return `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Boleta</th><th>Hora</th><th>Tipo</th><th>Comprobante</th>
                   <th>Detalle</th><th>Forma de pago</th><th class="numeric">Bs</th><th></th></tr></thead>
        <tbody>${till.movements.map((row) => `
            <tr class="${row.status === 'CANCELLED' ? 'muted' : ''}">
                <td>${escapeHtml(row.number)}</td>
                <td>${stamp(row.created_at)}</td>
                <td>${escapeHtml(row.category_name)}</td>
                <td>${escapeHtml(row.document_number || '—')}</td>
                <td>${escapeHtml(row.description || '')}</td>
                <td>${escapeHtml(PAYMENT_LABELS[row.payment_method] || row.payment_method)}</td>
                <td class="numeric">${money(row.amount)}</td>
                <td>${row.status === 'CANCELLED'
                    ? `<span class="badge badge-muted">Anulado por ${escapeHtml(row.cancelled_by)}</span>`
                    : `<button type="button" class="btn-icon is-delete cancel-expense" data-tip="Anular"
                               aria-label="Anular" data-id="${escapeHtml(row.expense_id)}">${
                               rowIcon('close')}</button>`}</td>
            </tr>`).join('')}</tbody>
    </table></div>`;
}

function expenseFormHtml(categories) {
    const active = categories.filter((category) => category.is_active);
    if (!active.length) {
        return `<p class="muted small">Todavía no hay tipos de egreso: el gerente los crea en
            Configuración.</p>`;
    }
    return `
        <p class="muted small">Lo que el local gasta para operar. Cada tipo dice si exige la
           factura; si no, escribe el número de recibo o la justificación.</p>
        <div class="field-row">
            <label class="field"><span>Tipo</span>
                <select id="expense-category">${active.map((category) =>
                    `<option value="${category.category_id}"
                             data-invoice="${category.requires_invoice}">${
                        escapeHtml(category.name)}</option>`).join('')}
                </select></label>
            <label class="field"><span>Forma de pago</span>
                <select id="expense-method">${SALE_PAYMENT_METHODS.map((method) =>
                    `<option value="${method}">${PAYMENT_LABELS[method]}</option>`).join('')}
                </select></label>
            <label class="field"><span>Monto (Bs)</span>
                <input type="number" id="expense-amount" min="0.01" step="0.01"></label>
        </div>
        <div class="field-row">
            <label class="field"><span id="expense-document-label">N.º de factura o recibo</span>
                <input type="text" id="expense-document" maxlength="60"></label>
            <label class="field"><span>Detalle o justificación</span>
                <input type="text" id="expense-description" maxlength="300"
                       placeholder="Qué se pagó y por qué"></label>
        </div>
        <button class="btn btn-primary" id="add-expense" data-btn-icon="plus">Registrar egreso</button>`;
}

/**
 * Paints the user's till and wires it.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountCash(host) {
    const till = await currentTillOrNull();
    if (!till) {
        await mountOpenForm(host);
        return;
    }
    const [categories, due] = await Promise.all([
        BillingService.listExpenseCategories().then((page) => page.items),
        BillingService.dueVouchers()
    ]);

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Caja y egresos</h1>
            <p class="muted">Turno del ${shortDate(till.business_day)}.
               ${till.expired ? '<strong class="danger">Es de un día anterior: ciérrala para '
                   + 'poder vender hoy.</strong>' : ''}</p>
        </div></header>
        ${tillSummaryHtml(till)}
        <section class="card" ${till.expired ? 'hidden' : ''}>
            <h3>Pagos a proveedores para hoy</h3>
            <div id="vouchers">${vouchersHtml(due, { canPay: true })}</div>
        </section>
        <section class="card" ${till.expired ? 'hidden' : ''}>
            <h3>Registrar un egreso</h3>
            ${expenseFormHtml(categories)}
        </section>
        <section class="card">
            <h3>Egresos del turno</h3>
            <div id="movements">${movementsHtml(till)}</div>
        </section>
        <div id="close-holder"></div>`;

    wireVouchers(host.querySelector('#vouchers'), () => mountCash(host));

    const category = host.querySelector('#expense-category');
    const label = host.querySelector('#expense-document-label');
    const relabel = () => {
        if (!category) return;
        const invoice = category.selectedOptions[0]?.dataset.invoice === 'true';
        label.textContent = invoice ? 'N.º de factura (obligatorio)' : 'N.º de recibo';
    };
    category?.addEventListener('change', relabel);
    relabel();

    const add = host.querySelector('#add-expense');
    add?.addEventListener('click', async () => {
        const done = setBusy(add, 'Registrando…');
        try {
            await BillingService.addExpense({
                category_id: Number(category.value),
                payment_method: host.querySelector('#expense-method').value,
                amount: Number(host.querySelector('#expense-amount').value),
                document_number: host.querySelector('#expense-document').value.trim() || null,
                description: host.querySelector('#expense-description').value.trim() || null
            });
            notify('Egreso registrado.', 'success');
            await mountCash(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar el egreso.'), 'error');
            done();
        }
    });

    host.querySelector('#movements').addEventListener('click', async (event) => {
        const button = event.target.closest('.cancel-expense');
        if (!button) return;
        try {
            await BillingService.cancelExpense(button.dataset.id);
            notify('Egreso anulado.', 'success');
            await mountCash(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo anular el egreso.'), 'error');
        }
    });

    mountCloseForm(host.querySelector('#close-holder'), till, {
        noteRequired: false,
        onClosed: () => mountCash(host)
    });
}
