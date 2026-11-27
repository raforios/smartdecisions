/**
 * Integración VENDER: what VENDER sent on a day, message by message: how
 * many of its items entered, those set aside with their reason, and why a
 * message refused whole did not enter. It shows the integration at work,
 * and answers at once what happens when something comes wrong.
 */
import { WmsService, errorText, reasonText } from '../services/WmsService.js';
import { escapeHtml, stamp } from '../ui.js';

const KINDS = {
    SUPPLIER: { label: 'Proveedores', items: 'proveedores' },
    WAREHOUSE: { label: 'Almacenes', items: 'almacenes' },
    CATALOG: { label: 'Catálogo', items: 'productos' },
    RECEIPT: { label: 'Ingreso', items: 'líneas' },
    ORDER: { label: 'Salida', items: 'líneas' }
};
const CHANNELS = { API: 'API', FILE: 'Plantilla Excel' };

/** Today in the browser's zone, as the date field writes it. */
const today = () => new Date().toLocaleDateString('en-CA');

function outcomeMarkup(one) {
    // A receipt resent with other quantities is not refused: it waits for the warehouse.
    if (one.refused === 'CONFIRMATION_REQUIRED') {
        return `<span class="badge badge-warn">Por confirmar</span> ${escapeHtml(reasonText(one.refused))}`;
    }
    if (one.refused) {
        return `<span class="badge badge-danger">Rechazado</span> ${escapeHtml(reasonText(one.refused))}`;
    }
    const kind = KINDS[one.kind];
    const parts = [`${one.accepted} ${kind.items} entraron`];
    if (one.withdrawn) parts.push(`${one.withdrawn} dados de baja`);
    if (one.rejected.length) parts.push(`${one.rejected.length} apartados`);
    const badge = one.rejected.length ? '<span class="badge badge-warn">Con observaciones</span>'
        : '<span class="badge badge-done">Completo</span>';
    return `${badge} ${parts.join(' · ')}`;
}

function documentMarkup(one) {
    if (!one.document_id) return '—';
    return `${one.kind === 'RECEIPT' ? 'Ingreso' : 'Pedido'} ${one.document_id}`;
}

function messagesMarkup(messages) {
    if (!messages.length) return '<p class="muted">Ese día no llegó ningún mensaje de VENDER.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Hora</th><th>Mensaje</th><th>Canal</th><th>Enviado por</th><th>Resultado</th>
                <th>Documento</th></tr></thead>
            <tbody>${messages.map((one) => `
                <tr><td>${stamp(one.received_at)}</td><td><strong>${KINDS[one.kind].label}</strong></td>
                    <td>${CHANNELS[one.channel]}</td><td>${escapeHtml(one.received_by || '—')}</td>
                    <td>${outcomeMarkup(one)}</td><td>${documentMarkup(one)}</td></tr>
                ${one.rejected.length ? `<tr class="detail-row"><td colspan="6"><ul class="change-list">
                    ${one.rejected.map((line) => `<li>${one.channel === 'FILE' ? 'Fila' : 'Posición'} ${line.line_number}
                        · <span class="code">${escapeHtml(line.code)}</span> · ${escapeHtml(reasonText(line.reason))}</li>`).join('')}
                </ul></td></tr>` : ''}`).join('')}
            </tbody>
        </table></div>`;
}

async function showDay(target, day) {
    target.innerHTML = '<p class="muted">Cargando…</p>';
    try {
        const answer = await WmsService.listMessages(day);
        target.innerHTML = messagesMarkup(answer.items);
    } catch (error) {
        target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudo leer lo que envió VENDER.'))}</p>`;
    }
}

export async function mountIntegration(host) {
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Integración VENDER</h1>
            <p>Cada mensaje que envía VENDER —proveedores, almacenes, catálogo, ingresos y salidas— con lo que entró
               y lo que se apartó con su motivo. Un mensaje que el API no puede leer (le falta un dato obligatorio)
               lo rechaza el API antes de llegar aquí.</p>
        </div></header>
        <section class="card">
            <form id="dayForm" class="panel-form" novalidate>
                <label class="field"><span>Día</span><input type="date" name="day" value="${today()}" max="${today()}"></label>
            </form>
            <div id="messages"></div>
        </section>`;
    const field = host.querySelector('#dayForm [name=day]');
    const target = host.querySelector('#messages');
    field.addEventListener('change', () => showDay(target, field.value || today()));
    await showDay(target, today());
}
