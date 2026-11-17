/**
 * The vehicles of a facility (Rafael, 17-nov-2026): a forklift or similar
 * with how much it carries by weight, in place of the pivot area. A move
 * made with one says how many trips it takes. Everybody sees the list; the
 * company's managers and the facility's person in charge keep it.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { escapeHtml, icon, notify } from '../ui.js';

const kilos = (value) => `${Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 })} kg`;

function panelMarkup(facility, vehicles, keeping) {
    return `
        <div class="card">
            <h3>Vehículos · ${escapeHtml(facility.code)} ${escapeHtml(facility.name)}</h3>
            <p class="muted small">Montacargas u otros vehículos con lo que cargan por peso. Al mover con uno, el sistema
               dice cuántos viajes hacen falta; también se puede mover a mano, sin vehículo.</p>
            <div class="table-wrapper"><table class="data-table" data-no-pager>
                <thead><tr><th>Vehículo</th><th class="numeric">Carga hasta</th>${keeping ? '<th></th>' : ''}</tr></thead>
                <tbody>${vehicles.map((one) => `
                    <tr data-id="${escapeHtml(one.vehicle_id)}"><td><strong>${escapeHtml(one.name)}</strong></td>
                        <td class="numeric">${kilos(one.capacity_kg)}</td>
                        ${keeping ? `<td class="row-actions">
                            <button type="button" class="btn-icon edit" data-tip="Corregir" aria-label="Corregir">${icon('edit')}</button>
                            <button type="button" class="btn-icon remove" data-tip="Quitar" aria-label="Quitar">${icon('trash')}</button>
                        </td>` : ''}</tr>`).join('')
                    || `<tr class="empty-row"><td colspan="${keeping ? 3 : 2}">Todavía no hay vehículos: los movimientos se hacen a mano.</td></tr>`}
                </tbody></table></div>
            ${keeping ? `<form id="vehicleForm" class="panel-form" novalidate>
                <div class="field-row">
                    <label class="field"><span>Nombre</span>
                        <input name="name" maxlength="60" placeholder="Montacargas 1" required></label>
                    <label class="field"><span>Carga hasta (kg)</span>
                        <input type="number" name="capacity_kg" min="1" step="any" placeholder="3000" required></label>
                </div>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel" data-btn-icon="close" id="vehiclesClose">Cerrar</button>
                    <button type="submit" class="btn btn-save" data-btn-icon="check" id="vehicleSave">Agregar</button>
                </div>
            </form>` : `<div class="form-actions">
                <button type="button" class="btn btn-cancel" data-btn-icon="close" id="vehiclesClose">Cerrar</button></div>`}
        </div>`;
}

/** Whether the caller keeps a facility's list: a manager or its person in charge. */
async function keeps(facility) {
    const caller = await WmsService.me();
    return caller.sees_all || (String(caller.facility_id) === String(facility.id) && caller.facility_role === 'RESPONSIBLE');
}

/** Shows the vehicles of a facility in `host`; `onClose` empties it. */
export async function mountVehicles(host, facility, onClose) {
    let vehicles;
    let keeping;
    try {
        [vehicles, keeping] = await Promise.all([WmsService.listVehicles(facility.id).then((one) => one.items),
                                                 keeps(facility)]);
    } catch (error) {
        notify(errorText(error, 'El servicio no respondió: no se pudieron leer los vehículos.'), 'error');
        return;
    }
    host.innerHTML = panelMarkup(facility, vehicles, keeping);
    const reload = () => mountVehicles(host, facility, onClose);
    host.querySelector('#vehiclesClose').addEventListener('click', onClose);
    host.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (!keeping) return;

    const form = host.querySelector('#vehicleForm');
    // The vehicle being corrected, if any; otherwise the form adds one.
    let editing = null;
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const body = { name: form.elements.name.value.trim(),
                       capacity_kg: Number(String(form.elements.capacity_kg.value).replace(',', '.')) };
        try {
            await (editing ? WmsService.updateVehicle(editing, body) : WmsService.createVehicle(facility.id, body));
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el vehículo no se guardó.'), 'error');
            return;
        }
        notify(editing ? 'Vehículo corregido.' : 'Vehículo agregado.', 'success');
        await reload();
    });
    host.querySelector('tbody').addEventListener('click', async (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        const vehicle = vehicles.find((one) => String(one.vehicle_id) === row.dataset.id);
        if (event.target.closest('.edit')) {
            editing = vehicle.vehicle_id;
            form.elements.name.value = vehicle.name;
            form.elements.capacity_kg.value = vehicle.capacity_kg;
            host.querySelector('#vehicleSave').lastChild.textContent = 'Guardar';
            form.elements.name.focus();
        }
        if (event.target.closest('.remove')) {
            try {
                await WmsService.removeVehicle(vehicle.vehicle_id);
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: el vehículo sigue en uso.'), 'error');
                return;
            }
            notify('Vehículo quitado.', 'success');
            await reload();
        }
    });
}
