/**
 * PayablesPage — what the shop owes its suppliers.
 *
 * Every purchase opens its account with its payment vouchers. The manager
 * reads here what is owed, to whom and when; the vouchers are paid at the
 * till, where whoever attends closes each one with the supplier's invoice or
 * receipt.
 */
import { BillingService, PAYMENT_LABELS, VOUCHER_LABELS, errorText } from '../services/BillingService.js';
import { escapeHtml, money, shortDate, stamp } from '../ui.js';

const ACCOUNT_LABELS = { OPEN: 'Abierta', PAID: 'Pagada', CANCELLED: 'Anulada' };

function vouchersHtml(account) {
    return `<div class="table-wrapper"><table class="data-table" data-no-pager>
        <thead><tr><th>Boleta</th><th>Vence</th><th>Estado</th><th>Forma de pago</th>
                   <th>Comprobante</th><th>Pagada</th><th class="numeric">Bs</th></tr></thead>
        <tbody>${account.vouchers.map((voucher) => `
            <tr>
                <td>${voucher.number}</td>
                <td>${shortDate(voucher.due_date)}${voucher.overdue
                    ? ' <span class="badge badge-danger">Vencida</span>' : ''}</td>
                <td>${escapeHtml(VOUCHER_LABELS[voucher.status] || voucher.status)}</td>
                <td>${escapeHtml(PAYMENT_LABELS[voucher.payment_method] || '—')}</td>
                <td>${escapeHtml(voucher.document_number || '—')}</td>
                <td>${voucher.paid_at ? `${stamp(voucher.paid_at)} · ${escapeHtml(voucher.paid_by)}` : '—'}</td>
                <td class="numeric">${money(voucher.amount)}</td>
            </tr>`).join('')}</tbody>
    </table></div>`;
}

async function load(host) {
    const holder = host.querySelector('#payables');
    try {
        const page = await BillingService.listPayables({
            supplier_id: host.querySelector('#supplier').value || null,
            status: host.querySelector('#status').value || null
        });
        host.querySelector('#owed').textContent = money(page.balance);
        holder.innerHTML = page.items.length ? `
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Cuenta</th><th>Proveedor</th><th>Pago</th><th>Estado</th>
                           <th class="numeric">Total</th><th class="numeric">Pagado</th>
                           <th class="numeric">Debe</th></tr></thead>
                <tbody>${page.items.map((account) => `
                    <tr class="account" data-id="${escapeHtml(account.payable_id)}" style="cursor: pointer">
                        <td>${escapeHtml(account.payable_id)}</td>
                        <td>${escapeHtml(account.supplier_name || '—')}</td>
                        <td>${account.on_credit ? 'A crédito' : 'Al contado'}</td>
                        <td>${ACCOUNT_LABELS[account.status] || account.status}</td>
                        <td class="numeric">${money(account.amount)}</td>
                        <td class="numeric">${money(account.paid)}</td>
                        <td class="numeric">${money(account.balance)}</td>
                    </tr>
                    <tr class="detail-row" data-for="${escapeHtml(account.payable_id)}" hidden>
                        <td colspan="7">${vouchersHtml(account)}</td>
                    </tr>`).join('')}</tbody>
            </table></div>`
            : '<p class="muted small">No hay cuentas por pagar con ese filtro.</p>';
    } catch (error) {
        holder.innerHTML = `<p class="muted small">${
            escapeHtml(errorText(error, 'No se pudieron leer las cuentas por pagar.'))}</p>`;
    }
}

/**
 * Paints the accounts payable and wires the filters.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountPayables(host) {
    const [suppliers, due] = await Promise.all([
        BillingService.listSuppliers().then((page) => page.items),
        BillingService.dueVouchers()
    ]);
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Cuentas por pagar</h1>
            <p class="muted">Lo que se debe a cada proveedor, boleta por boleta. Las boletas se
               pagan en la caja, con el número de factura o recibo.</p>
        </div></header>
        <div class="sd-grid sd-grid-half">
            <div class="sd-stat"><p class="sd-stat-label">Se debe</p>
                <p class="sd-stat-value">Bs <span id="owed">—</span></p>
                <p class="sd-stat-other">boletas vigentes sin pagar</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Para hoy y vencido</p>
                <p class="sd-stat-value">Bs ${money(due.total)}</p>
                <p class="sd-stat-other">${due.items.length} boleta(s)${due.blocking
                    ? ' · impiden abrir la caja' : ''}</p></div>
        </div>
        <section class="card">
            <div class="field-row">
                <label class="field"><span>Proveedor</span>
                    <select id="supplier"><option value="">Todos</option>${suppliers.map((supplier) =>
                        `<option value="${supplier.id}">${escapeHtml(supplier.name)}</option>`).join('')}
                    </select></label>
                <label class="field"><span>Estado</span>
                    <select id="status">
                        <option value="OPEN">Abiertas</option>
                        <option value="">Todas</option>
                        <option value="PAID">Pagadas</option>
                    </select></label>
            </div>
            <div id="payables"><p class="muted small">Cargando…</p></div>
        </section>`;
    host.querySelector('#supplier').addEventListener('change', () => load(host));
    host.querySelector('#status').addEventListener('change', () => load(host));
    host.querySelector('#payables').addEventListener('click', (event) => {
        const row = event.target.closest('tr.account');
        if (!row) return;
        const detail = host.querySelector(`tr[data-for="${CSS.escape(row.dataset.id)}"]`);
        detail.hidden = !detail.hidden;
    });
    await load(host);
}
