/**
 * Facilities: the client's sites. A facility is created in three steps: its
 * data and coordinates, which put it on the map; how many vertices its ground
 * has; and those vertices marked on the map. Only a closed outline with that
 * number of vertices is saved, and its surface, perimeter and sides are
 * measured from it. Opening one goes to its plan. A facility is in use as
 * soon as one of its warehouses is, and has no status of its own; while none
 * is in use it is deleted with its warehouses.
 */
import { MIN_VERTICES, measure } from '../geo.js';
import {
    isComplete, measuresMarkup, OUTLINE_PROBLEMS, statusText, verticesMarkup, wireVertexControls
} from '../outlineForm.js';
import { mountSiteMap } from '../siteMap.js';
import { errorText } from '../services/WmsService.js';
import { createSample, deleteFacility, listFacilities, listWarehouses, saveFacility } from '../store.js';
import { escapeHtml, icon, notify, selection, squareMetres } from '../ui.js';
import { getRole } from '../../common/js/session/auth.js';
import { mountMembers } from './membersPanel.js';
import { mountVehicles } from './vehiclesPanel.js';

// Who gives and takes the roles in a facility: the company's managers.
const MANAGERS = ['ADMIN', 'MANAGER'];

const FIELDS = [
    ['code', 'Código', 'text'], ['name', 'Nombre', 'text'], ['city', 'Ciudad', 'text'],
    ['address', 'Dirección', 'text'], ['phone', 'Teléfono', 'text'], ['email', 'Correo', 'email'],
    ['lat', 'Latitud', 'coordinate'], ['lng', 'Longitud', 'coordinate']
];
const REQUIRED = ['code', 'name', 'city', 'lat', 'lng'];

/**
 * A coordinate as people write or paste it: with a decimal point or comma,
 * spaces, a degree sign. Not a number input: the browser empties those when
 * the text is not a plain number in its own locale.
 */
function coordinateOf(text) {
    const clean = String(text).replace(/[°\s]/g, '');
    const decimal = clean.includes('.') ? clean : clean.replace(',', '.');
    return /^[+-]?\d+(\.\d+)?$/.test(decimal) ? Number(decimal) : NaN;
}

/**
 * Latitude and longitude pasted together («-17.3934, -66.1568»), or null.
 * With decimal points a comma separates them; with decimal commas, a
 * semicolon or a space does.
 */
function pairOf(text) {
    const clean = String(text).replace(/°/g, '').trim();
    const separator = clean.includes('.') ? /[,;\s]+/ : /\s*;\s*|\s+/;
    const parts = clean.split(separator).filter(Boolean);
    if (parts.length !== 2) return null;
    const [lat, lng] = parts.map(coordinateOf);
    return Number.isFinite(lat) && Number.isFinite(lng) ? { lat, lng } : null;
}

function formMarkup(facility) {
    const value = (key) => escapeHtml(facility ? facility[key] ?? '' : '');
    const count = facility?.boundary?.length || 0;
    return `
        <form class="card" id="facilityForm" novalidate>
            <h3>${facility ? 'Corregir la instalación' : 'Nueva instalación'}</h3>
            <p class="panel-label">1 · Datos y ubicación</p>
            <p class="muted small">El mapa abre donde estás. Haz clic en el mapa o arrastra el pin hasta la
               instalación: la latitud y la longitud se llenan solas. También puedes escribirlas.</p>
            <div class="field-row">${FIELDS.map(([key, label, type]) => `
                <label class="field"><span>${label}</span>
                    <input type="${type === 'coordinate' ? 'text' : type}" name="${key}" value="${value(key)}"
                           ${type === 'coordinate' ? `inputmode="decimal" placeholder="${key === 'lat' ? '-17.3934' : '-66.1568'}"` : ''}
                           ${REQUIRED.includes(key) ? 'required' : ''}></label>`).join('')}
            </div>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" data-btn-icon="pin" id="locate">Ubicar en el mapa</button>
            </div>
            <p class="panel-label">2 · Terreno</p>
            ${verticesMarkup(count, 'Marcar el terreno')}
            <div class="site-layout">
                <div class="site-map" id="siteMap"></div>
                <aside class="site-measures" id="siteMeasures"></aside>
            </div>
            <div class="form-actions">
                <button type="button" class="btn btn-cancel" data-btn-icon="close" id="facilityCancel">Cancelar</button>
                <button type="submit" class="btn btn-save" data-btn-icon="check" id="facilitySave">Guardar</button>
            </div>
        </form>`;
}

export async function mountFacilities(host, { go }) {
    const facilities = await listFacilities();
    const counts = await Promise.all(facilities.map((one) => listWarehouses(one.id)));
    const inUse = counts.map((warehouses) => warehouses.some((one) => one.in_use));
    const managing = MANAGERS.includes(getRole());
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Instalaciones</h1>
            <p>Cada instalación tiene su terreno marcado en el mapa y, dentro, sus almacenes.
               Cada usuario trabaja en una instalación.</p>
        </div></header>
        <section class="card">
            ${managing ? `<div class="form-actions">
                <button type="button" class="btn btn-primary" data-btn-icon="plus" id="facilityNew">Nueva instalación</button>
                <button type="button" class="btn btn-ghost" data-btn-icon="refresh" id="facilitySample">Crear el ejemplo</button>
            </div>` : ''}
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Código</th><th>Nombre</th><th>Ciudad</th><th>Estado</th><th class="numeric">Almacenes</th>
                    <th class="numeric">Superficie</th><th></th></tr></thead>
                <tbody>${facilities.map((one, index) => `
                    <tr data-id="${escapeHtml(one.id)}">
                        <td><strong>${escapeHtml(one.code)}</strong></td>
                        <td>${escapeHtml(one.name)}${one.is_sample ? ' <span class="badge badge-info">ejemplo</span>' : ''}</td>
                        <td>${escapeHtml(one.city)}</td>
                        <td>${inUse[index] ? '<span class="badge badge-info">en uso</span>'
                            : '<span class="badge badge-warn">en construcción</span>'}</td>
                        <td class="numeric">${counts[index].length}</td>
                        <td class="numeric">${one.area_m2 ? squareMetres(one.area_m2) : '<span class="muted">sin terreno</span>'}</td>
                        <td class="row-actions">
                            <button type="button" class="btn-icon open" data-tip="Abrir el plano" aria-label="Abrir el plano">${icon('play')}</button>
                            <button type="button" class="btn-icon edit" data-tip="Corregir" aria-label="Corregir">${icon('edit')}</button>
                            <button type="button" class="btn-icon vehicles" data-tip="Vehículos" aria-label="Vehículos">${icon('routes')}</button>
                            ${managing ? `<button type="button" class="btn-icon people" data-tip="Personas" aria-label="Personas">${icon('clients')}</button>` : ''}
                            ${inUse[index] || !managing ? '' : `
                            <button type="button" class="btn-icon remove" data-tip="Eliminar" aria-label="Eliminar">${icon('trash')}</button>`}
                        </td>
                    </tr>`).join('') || '<tr class="empty-row"><td colspan="7">Todavía no hay instalaciones.</td></tr>'}
                </tbody>
            </table></div>
        </section>
        <div id="facilityEditor"></div>`;

    const editor = host.querySelector('#facilityEditor');
    let siteMap = null;
    const closeEditor = () => {
        siteMap?.destroy();
        siteMap = null;
        editor.innerHTML = '';
    };

    const openEditor = (facility) => {
        closeEditor();
        editor.innerHTML = formMarkup(facility);
        const form = editor.querySelector('#facilityForm');
        const status = form.querySelector('#outlineStatus');
        const figures = form.querySelector('#siteMeasures');
        let outline = { points: facility?.boundary || [], expected: facility?.boundary?.length || 0,
                        closed: (facility?.boundary?.length || 0) >= MIN_VERTICES };
        const show = (next) => {
            outline = next;
            status.textContent = statusText(outline);
            figures.innerHTML = measuresMarkup(outline);
        };
        show(outline);

        const pinOf = () => ({ lat: coordinateOf(form.elements.lat.value), lng: coordinateOf(form.elements.lng.value) });
        siteMap = mountSiteMap(form.querySelector('#siteMap'), {
            pin: facility ? { lat: facility.lat, lng: facility.lng } : null,
            boundary: facility?.boundary || [],
            onPin: ({ lat, lng }) => {
                form.elements.lat.value = lat.toFixed(7);
                form.elements.lng.value = lng.toFixed(7);
            },
            onOutline: show
        });

        // The map goes to the facility's coordinates as soon as both are written.
        const validPin = ({ lat, lng }) => Number.isFinite(lat) && Number.isFinite(lng) &&
            Math.abs(lat) <= 90 && Math.abs(lng) <= 180;
        ['lat', 'lng'].forEach((key) => form.elements[key].addEventListener('change', () => {
            const pair = pairOf(form.elements[key].value);
            if (pair) {
                form.elements.lat.value = pair.lat;
                form.elements.lng.value = pair.lng;
            }
            if (validPin(pinOf())) siteMap.locate(pinOf().lat, pinOf().lng);
        }));
        form.querySelector('#locate').addEventListener('click', () => {
            if (!validPin(pinOf())) {
                notify('Escribe una latitud entre -90 y 90 y una longitud entre -180 y 180.', 'error');
                return;
            }
            siteMap.locate(pinOf().lat, pinOf().lng);
        });
        wireVertexControls(form, siteMap, notify);
        form.querySelector('#facilityCancel').addEventListener('click', closeEditor);
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!form.reportValidity()) return;
            if (!validPin(pinOf())) {
                notify('Escribe una latitud entre -90 y 90 y una longitud entre -180 y 180.', 'error');
                return;
            }
            if (!isComplete(outline, form)) {
                notify(OUTLINE_PROBLEMS.INCOMPLETE, 'error');
                return;
            }
            const measures = measure(outline.points);
            if (!measures.valid) {
                notify(OUTLINE_PROBLEMS[measures.reason], 'error');
                return;
            }
            const data = Object.fromEntries(FIELDS.map(([key, , type]) =>
                [key, type === 'coordinate' ? coordinateOf(form.elements[key].value) : form.elements[key].value.trim()]));
            const done = window.SD_UI.setButtonBusy(form.querySelector('#facilitySave'), 'Guardando…');
            try {
                await saveFacility({ ...(facility || {}), ...data, boundary: outline.points });
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: la instalación no se guardó.'), 'error');
                return;
            } finally {
                done();
            }
            notify('Instalación guardada.', 'success');
            closeEditor();
            await mountFacilities(host, { go });
        });
        form.scrollIntoView({ behavior: 'smooth', block: 'start' });
        siteMap.refresh();
    };

    /** Asks below the table before deleting: it does not go back. */
    const confirmDelete = (facility, warehouses) => {
        closeEditor();
        editor.innerHTML = `
            <div class="card">
                <h3>Eliminar ${escapeHtml(facility.code)} · ${escapeHtml(facility.name)}</h3>
                <p>${warehouses ? `Se elimina la instalación con ${warehouses === 1 ? 'su almacén' : `sus ${warehouses} almacenes`}
                   y todo lo que tienen dentro: pasillos, elementos, los productos ubicados en las pruebas y sus
                   movimientos.` : 'Se elimina la instalación con su terreno.'} No se puede deshacer.</p>
                <div class="form-actions">
                    <button type="button" class="btn btn-cancel" data-btn-icon="close" id="deleteNo">Cancelar</button>
                    <button type="button" class="btn btn-delete" data-btn-icon="trash" id="deleteYes">Eliminar</button>
                </div>
            </div>`;
        editor.querySelector('#deleteNo').addEventListener('click', closeEditor);
        editor.querySelector('#deleteYes').addEventListener('click', async (event) => {
            const done = window.SD_UI.setButtonBusy(event.currentTarget, 'Eliminando…');
            try {
                await deleteFacility(facility.id);
            } catch (error) {
                notify(errorText(error, 'El servicio no respondió: la instalación sigue.'), 'error');
                return;
            } finally {
                done();
            }
            notify(`${facility.code} eliminada con sus almacenes.`, 'success');
            closeEditor();
            await mountFacilities(host, { go });
        });
        editor.scrollIntoView({ behavior: 'smooth', block: 'start' });
    };

    // Only the company's managers create facilities (the service refuses anybody else too).
    host.querySelector('#facilityNew')?.addEventListener('click', () => openEditor(null));
    host.querySelector('#facilitySample')?.addEventListener('click', async (event) => {
        closeEditor();
        const done = window.SD_UI.setButtonBusy(event.currentTarget, 'Creando…');
        try {
            const created = await createSample();
            notify(created ? 'Se creó la instalación de ejemplo con sus tres almacenes.'
                : 'La instalación de ejemplo ya existe.', created ? 'success' : 'info');
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el ejemplo no se creó.'), 'error');
            return;
        } finally {
            done();
        }
        await mountFacilities(host, { go });
    });
    host.querySelector('tbody').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        const facility = facilities.find((one) => one.id === row.dataset.id);
        if (event.target.closest('.edit')) openEditor(facility);
        if (event.target.closest('.vehicles')) {
            closeEditor();
            mountVehicles(editor, facility, closeEditor);
        }
        if (event.target.closest('.people')) {
            closeEditor();
            mountMembers(editor, facility, closeEditor);
        }
        if (event.target.closest('.remove')) confirmDelete(facility, counts[facilities.indexOf(facility)].length);
        if (event.target.closest('.open')) {
            selection.facility = facility.id;
            go('plan');
        }
    });
}
