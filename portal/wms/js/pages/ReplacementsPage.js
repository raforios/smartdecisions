/**
 * Reemplazos por confirmar: the receipts VENDER resent with other
 * quantities. None changes by itself: the person in charge or an operator
 * checks that the quantities are indeed different and confirms it (the
 * receipt takes them: what grew is placed, what shrank taken back) or
 * refuses it (the receipt stays, and the resend is an inconsistency).
 * The ones already decided are listed too, to see who decided and when.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { escapeHtml, icon, notify, stamp } from '../ui.js';

const STATES = { PENDING: 'Por confirmar', APPLIED: 'Confirmados', REFUSED: 'Rechazados' };
const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

function differencesMarkup(differences) {
    return differences.map((one) => `<span class="code">${escapeHtml(one.sku)}</span>${one.lot ? ` · ${escapeHtml(one.lot)}` : ''}:
        ${number(one.quantity_recorded)} → <strong>${number(one.quantity_sent)}</strong> u.`).join('<br>');
}

function rowsMarkup(items, state) {
    if (!items.length) {
        return `<p class="muted">${state === 'PENDING' ? 'Ningún ingreso reenviado espera confirmación.' : 'No hay reemplazos en este estado.'}</p>`;
    }
    const pending = state === 'PENDING';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Llegó</th><th>Ingreso</th><th>Almacén VENDER</th><th>Proveedor</th>
                <th>Registrado → reenviado</th>${pending ? '<th></th>' : '<th>Decidió</th>'}</tr></thead>
            <tbody>${items.map((one) => `
                <tr data-id="${one.replacement_id}"><td class="nowrap">${stamp(one.sent_at)}</td>
                    <td class="nowrap">${escapeHtml(one.vender_id || '—')}<br><span class="muted">N.º WMS ${one.request_id}</span></td>
                    <td>${escapeHtml(one.vender_warehouse_code)}</td><td>${escapeHtml(one.supplier_name)}</td>
                    <td>${differencesMarkup(one.differences)}</td>
                    ${pending ? `<td class="nowrap">
                        <button type="button" class="btn-icon apply" data-tip="Confirmar: el ingreso toma las cantidades reenviadas"
                            aria-label="Confirmar">${icon('check')}</button>
                        <button type="button" class="btn-icon refuse" data-tip="Rechazar: el ingreso queda como estaba"
                            aria-label="Rechazar">${icon('trash')}</button></td>`
                        : `<td>${escapeHtml(one.decided_by || '—')}<br><span class="muted nowrap">${one.decided_at ? stamp(one.decided_at) : '—'}</span></td>`}
                </tr>`).join('')}
            </tbody></table></div>`;
}

export async function mountReplacements(host) {
    let state = 'PENDING';
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Reemplazos por confirmar</h1>
            <p>Cuando VENDER reenvía un ingreso con otras cantidades, el WMS no lo cambia solo: confirma que la cantidad
               es otra y el ingreso toma la reenviada (lo que sube se ubica y lo que baja se saca de las últimas ubicaciones),
               o recházalo y el ingreso queda como estaba, como inconsistencia en el reporte.</p>
        </div></header>
        <section class="card">
            <div class="form-actions">
                ${Object.entries(STATES).map(([id, label]) => `<button type="button" class="btn ${id === state ? 'btn-primary' : 'btn-ghost'}"
                    data-state="${id}" aria-pressed="${id === state}">${label}</button>`).join('')}
            </div>
            <div id="replacementRows" class="results"><p class="muted">Cargando…</p></div>
        </section>`;
    const target = host.querySelector('#replacementRows');
    const show = async () => {
        try {
            target.innerHTML = rowsMarkup((await WmsService.listReplacements(state)).items, state);
        } catch (error) {
            target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudieron leer los reemplazos.'))}</p>`;
        }
    };
    host.querySelectorAll('[data-state]').forEach((button) => button.addEventListener('click', () => {
        state = button.dataset.state;
        host.querySelectorAll('[data-state]').forEach((one) => {
            const on = one === button;
            one.setAttribute('aria-pressed', String(on));
            one.classList.toggle('btn-primary', on);
            one.classList.toggle('btn-ghost', !on);
        });
        show();
    }));
    target.addEventListener('click', async (event) => {
        const button = event.target.closest('.apply, .refuse');
        if (!button) return;
        const id = button.closest('tr').dataset.id;
        const apply = button.classList.contains('apply');
        button.disabled = true;
        try {
            await (apply ? WmsService.applyReplacement(id) : WmsService.refuseReplacement(id));
            notify(apply ? 'Reemplazo confirmado: el ingreso tiene las cantidades reenviadas.'
                : 'Reemplazo rechazado: el ingreso quedó como estaba.', 'success');
        } catch (error) {
            notify(errorText(error, 'No se pudo decidir el reemplazo.'), 'error');
        }
        await show();
    });
    await show();
}
