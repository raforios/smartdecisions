/**
 * ReceivablesPage — what customers owe for their sales on credit.
 *
 * Each sale with a part on credit opens its account in instalments. A
 * collection enters the till of whoever collects, never more than an
 * instalment owes; a collection cancelled stops counting. Filtered by the
 * customer's NIT or CI it is their statement.
 */
import {
    BillingService, PAYMENT_LABELS, SALE_PAYMENT_METHODS, errorText
} from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, shortDate, stamp, rowIcon } from '../ui.js';

const ACCOUNT_LABELS = { OPEN: 'Abierta', PAID: 'Pagada', CANCELLED: 'Anulada' };

function detailHtml(account) {
    const open = account.status === 'OPEN';
    return `
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Cuota</th><th>Vence</th><th class="numeric">Monto</th>
                       <th class="numeric">Cobrado</th><th class="numeric">Debe</th></tr></thead>
            <tbody>${account.installments.map((part) => `
                <tr><td>${part.number}</td>
                    <td>${shortDate(part.due_date)}${part.overdue
                        ? ' <span class="badge badge-danger">Vencida</span>' : ''}</td>
                    <td class="numeric">${money(part.amount)}</td>
                    <td class="numeric">${money(part.collected)}</td>
                    <td class="numeric">${money(part.balance)}</td></tr>`).join('')}</tbody>
        </table></div>
        ${account.collections.length ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Cobro</th><th>Cuota</th><th>Forma de pago</th><th>Quién</th>
                       <th class="numeric">Bs</th><th></th></tr></thead>
            <tbody>${account.collections.map((row) => `
                <tr class="${row.status === 'CANCELLED' ? 'muted' : ''}">
                    <td>${stamp(row.created_at)}</td><td>${row.installment_number}</td>
                    <td>${escapeHtml(PAYMENT_LABELS[row.payment_method] || row.payment_method)}</td>
                    <td>${escapeHtml(row.collected_by || '')}</td>
                    <td class="numeric">${money(row.amount)}</td>
                    <td>${row.status === 'CANCELLED' ? '<span class="badge badge-muted">Anulado</span>'
                        : `<button type="button" class="btn-icon is-delete cancel-collection"
                            data-id="${escapeHtml(row.collection_id)}" data-tip="Anular"
                            aria-label="Anular">${rowIcon('close')}</button>`}</td>
                </tr>`).join('')}</tbody>
        </table></div>` : ''}
        ${open ? `<div class="field-row" data-account="${escapeHtml(account.receivable_id)}">
            <label class="field"><span>Cuota</span>
                <select class="collect-number">${account.installments.filter((part) => part.balance > 0)
                    .map((part) => `<option value="${part.number}">${part.number} — debe ${
                        money(part.balance)}</option>`).join('')}</select></label>
            <label class="field"><span>Monto (Bs)</span>
                <input type="number" class="collect-amount" min="0.01" step="0.01"></label>
            <label class="field"><span>Forma de pago</span>
                <select class="collect-method">${SALE_PAYMENT_METHODS.map((method) =>
                    `<option value="${method}">${PAYMENT_LABELS[method]}</option>`).join('')}</select></label>
            <button class="btn btn-primary collect" data-btn-icon="plus" type="button">Cobrar</button>
        </div>` : ''}`;
}

async function load(host) {
    const holder = host.querySelector('#receivables');
    try {
        const page = await BillingService.listReceivables({
            document: host.querySelector('#document').value.trim() || null,
            status: host.querySelector('#status').value || null
        });
        host.querySelector('#owed').textContent = money(page.balance);
        holder.innerHTML = page.items.length ? `
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Venta</th><th>Cliente</th><th>Estado</th>
                           <th class="numeric">Financiado</th><th class="numeric">Cobrado</th>
                           <th class="numeric">Debe</th></tr></thead>
                <tbody>${page.items.map((account) => `
                    <tr class="account" data-id="${escapeHtml(account.receivable_id)}" style="cursor: pointer">
                        <td>${escapeHtml(account.sale_number)}</td>
                        <td>${escapeHtml(account.customer_name || '')}
                            <span class="muted">${escapeHtml(account.customer_document)}</span></td>
                        <td>${ACCOUNT_LABELS[account.status] || account.status}</td>
                        <td class="numeric">${money(account.financed)}</td>
                        <td class="numeric">${money(account.collected)}</td>
                        <td class="numeric">${money(account.balance)}</td>
                    </tr>
                    <tr class="detail-row" data-for="${escapeHtml(account.receivable_id)}" hidden>
                        <td colspan="6">${detailHtml(account)}</td>
                    </tr>`).join('')}</tbody>
            </table></div>`
            : '<p class="muted small">No hay cuentas por cobrar con ese filtro.</p>';
    } catch (error) {
        holder.innerHTML = `<p class="muted small">${
            escapeHtml(errorText(error, 'No se pudieron leer las cuentas por cobrar.'))}</p>`;
    }
}

/**
 * Paints the accounts receivable and wires the collections.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountReceivables(host) {
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Cuentas por cobrar</h1>
            <p class="muted">Las ventas a crédito y sus cuotas. El cobro entra en tu caja abierta;
               con el NIT o CI del cliente ves su estado de cuenta.</p>
        </div></header>
        <div class="sd-stat"><p class="sd-stat-label">Por cobrar</p>
            <p class="sd-stat-value">Bs <span id="owed">—</span></p>
            <p class="sd-stat-other">de las cuentas listadas</p></div>
        <section class="card">
            <div class="field-row">
                <label class="field"><span>NIT / CI del cliente</span>
                    <input type="text" id="document" inputmode="numeric"></label>
                <label class="field"><span>Estado</span>
                    <select id="status">
                        <option value="OPEN">Abiertas</option>
                        <option value="">Todas</option>
                        <option value="PAID">Pagadas</option>
                    </select></label>
                <button class="btn btn-secondary" id="search" data-btn-icon="filter" type="button">Buscar</button>
            </div>
            <div id="receivables"><p class="muted small">Cargando…</p></div>
        </section>`;
    host.querySelector('#search').addEventListener('click', () => load(host));
    host.querySelector('#status').addEventListener('change', () => load(host));
    host.querySelector('#receivables').addEventListener('click', async (event) => {
        const row = event.target.closest('tr.account');
        if (row) {
            const detail = host.querySelector(`tr[data-for="${CSS.escape(row.dataset.id)}"]`);
            detail.hidden = !detail.hidden;
            return;
        }
        const collect = event.target.closest('.collect');
        const cancel = event.target.closest('.cancel-collection');
        try {
            if (collect) {
                const form = collect.closest('[data-account]');
                const done = setBusy(collect, 'Cobrando…');
                try {
                    await BillingService.collect(form.dataset.account, {
                        installment_number: Number(form.querySelector('.collect-number').value),
                        amount: Number(form.querySelector('.collect-amount').value),
                        payment_method: form.querySelector('.collect-method').value
                    });
                } finally {
                    done();
                }
                notify('Cobro registrado en tu caja.', 'success');
                await load(host);
            } else if (cancel) {
                await BillingService.cancelCollection(cancel.dataset.id);
                notify('Cobro anulado.', 'success');
                await load(host);
            }
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar el cobro.'), 'error');
        }
    });
    await load(host);
}
