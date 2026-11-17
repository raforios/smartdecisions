/**
 * Who works in a facility (the data model presented on 12-nov-2026): its
 * person in charge, who also designs its layout, and its operators. A user
 * works in one facility at a time; only the company's managers give and
 * take roles. The user must exist in AUTH with the company's client.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { escapeHtml, icon, notify } from '../ui.js';

const ROLES = { RESPONSIBLE: 'Responsable', OPERATOR: 'Operador' };

function panelMarkup(facility, members) {
    return `
        <div class="card">
            <h3>Personas · ${escapeHtml(facility.code)} ${escapeHtml(facility.name)}</h3>
            <p class="muted small">El responsable también diseña el layout de la instalación; el operador recibe, ubica
               y despacha. Cada persona trabaja en una sola instalación.</p>
            <div class="table-wrapper"><table class="data-table" data-no-pager>
                <thead><tr><th>Correo</th><th>Rol</th><th></th></tr></thead>
                <tbody>${members.map((one) => `
                    <tr data-email="${escapeHtml(one.user_email)}"><td>${escapeHtml(one.user_email)}</td>
                        <td>${ROLES[one.role]}</td>
                        <td class="row-actions"><button type="button" class="btn-icon remove" data-tip="Quitar"
                            aria-label="Quitar">${icon('trash')}</button></td></tr>`).join('')
                    || '<tr class="empty-row"><td colspan="3">Todavía nadie trabaja aquí.</td></tr>'}
                </tbody></table></div>
            <form id="memberForm" class="panel-form" novalidate>
                <div class="field-row">
                    <label class="field"><span>Correo</span>
                        <input type="email" name="user_email" maxlength="120" placeholder="almacen@empresa.com" required></label>
                    <label class="field"><span>Rol</span>
                        <select name="role">${Object.entries(ROLES).map(([value, label]) =>
                            `<option value="${value}">${label}</option>`).join('')}</select></label>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel" data-btn-icon="close" id="membersClose">Cerrar</button>
                    <button type="submit" class="btn btn-save" data-btn-icon="check">Asignar</button>
                </div>
            </form>
        </div>`;
}

/** Shows the people of a facility in `host`; `onClose` empties it. */
export async function mountMembers(host, facility, onClose) {
    let members;
    try {
        members = (await WmsService.listMembers(facility.id)).items;
    } catch (error) {
        notify(errorText(error, 'El servicio no respondió: no se pudo leer quién trabaja aquí.'), 'error');
        return;
    }
    host.innerHTML = panelMarkup(facility, members);
    const reload = () => mountMembers(host, facility, onClose);
    host.querySelector('#membersClose').addEventListener('click', onClose);
    const form = host.querySelector('#memberForm');
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        try {
            await WmsService.saveMember(facility.id, { user_email: form.elements.user_email.value.trim(),
                                                       role: form.elements.role.value });
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: la persona no se asignó.'), 'error');
            return;
        }
        notify('Persona asignada.', 'success');
        await reload();
    });
    host.querySelector('tbody').addEventListener('click', async (event) => {
        const row = event.target.closest('tr[data-email]');
        if (!row || !event.target.closest('.remove')) return;
        try {
            await WmsService.removeMember(facility.id, row.dataset.email);
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: la persona sigue asignada.'), 'error');
            return;
        }
        notify('Persona quitada de la instalación.', 'success');
        await reload();
    });
    host.scrollIntoView({ behavior: 'smooth', block: 'start' });
}
