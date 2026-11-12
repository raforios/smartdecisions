/**
 * Facilities: the client's sites. A facility is created in three steps: its
 * data and coordinates, which put it on the map; how many vertices its ground
 * has; and those vertices marked on the map. Only a closed outline with that
 * number of vertices is saved, and its surface, perimeter and sides are
 * measured from it. Opening one goes to its plan.
 */
import { MIN_VERTICES, measure } from '../geo.js';
import { mountSiteMap } from '../siteMap.js';
import { listFacilities, listWarehouses, resetSample, saveFacility } from '../store.js';
import { escapeHtml, icon, metres, notify, numberOf, selection, squareMetres } from '../ui.js';

const FIELDS = [
    ['code', 'Código', 'text'], ['name', 'Nombre', 'text'], ['city', 'Ciudad', 'text'],
    ['address', 'Dirección', 'text'], ['phone', 'Teléfono', 'text'], ['email', 'Correo', 'email'],
    ['lat', 'Latitud', 'number'], ['lng', 'Longitud', 'number']
];
const REQUIRED = ['code', 'name', 'city', 'lat', 'lng'];
const MAX_VERTICES = 50;

const OUTLINE_PROBLEMS = {
    TOO_FEW_VERTICES: 'El terreno necesita al menos tres vértices.',
    CROSSES_ITSELF: 'Los lados del terreno se cruzan: mueve o vuelve a marcar los vértices.',
    NO_SURFACE: 'Los vértices no encierran una superficie.'
};

function formMarkup(facility) {
    const value = (key) => escapeHtml(facility ? facility[key] ?? '' : '');
    const count = facility?.boundary?.length || '';
    return `
        <form class="card" id="facilityForm" novalidate>
            <h3>${facility ? 'Corregir la instalación' : 'Nueva instalación'}</h3>
            <p class="panel-label">1 · Datos y ubicación</p>
            <div class="field-row">${FIELDS.map(([key, label, type]) => `
                <label class="field"><span>${label}</span>
                    <input type="${type}" name="${key}" value="${value(key)}"
                           ${type === 'number' ? 'step="any"' : ''}
                           ${REQUIRED.includes(key) ? 'required' : ''}></label>`).join('')}
            </div>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" data-btn-icon="pin" id="locate">Ubicar en el mapa</button>
            </div>
            <p class="panel-label">2 · Terreno</p>
            <div class="field-row">
                <label class="field"><span>Cantidad de vértices</span>
                    <input type="number" name="vertices" min="${MIN_VERTICES}" max="${MAX_VERTICES}" step="1"
                           value="${count}" required></label>
                <div class="form-actions">
                    <button type="button" class="btn btn-primary" data-btn-icon="plus" id="startOutline">Marcar el terreno</button>
                    <button type="button" class="btn btn-ghost" data-btn-icon="undo" id="undoVertex">Deshacer el último vértice</button>
                </div>
            </div>
            <p class="site-status" id="outlineStatus"></p>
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

function statusText({ points, expected, closed }) {
    if (!expected) return 'Escribe cuántos vértices tiene el terreno y pulsa «Marcar el terreno».';
    if (!closed) return `Haz clic en el mapa para marcar el vértice ${points.length + 1} de ${expected}.`;
    return 'Terreno cerrado. Puedes arrastrar cualquier vértice para ajustarlo.';
}

function measuresMarkup(outline) {
    if (!outline.closed) {
        return `<p class="muted">La superficie, el perímetro y los lados aparecen al cerrar el terreno.</p>`;
    }
    const measures = measure(outline.points);
    if (!measures.valid) return `<p class="site-problem">${OUTLINE_PROBLEMS[measures.reason]}</p>`;
    return `
        <dl class="site-figures">
            <div><dt>Superficie</dt><dd>${squareMetres(measures.area_m2)}</dd></div>
            <div><dt>Perímetro</dt><dd>${metres(Math.round(measures.perimeter_m * 10) / 10)}</dd></div>
            <div><dt>Ancho × largo</dt><dd>${metres(Math.round(measures.width_m))} × ${metres(Math.round(measures.length_m))}</dd></div>
        </dl>
        <p class="panel-label">Lados</p>
        <ol class="site-sides">${measures.sides_m.map((side, index) => `
            <li><span>${index + 1} → ${(index + 1) % measures.sides_m.length + 1}</span>
                <strong>${metres(Math.round(side * 10) / 10)}</strong></li>`).join('')}
        </ol>`;
}

export async function mountFacilities(host, { go }) {
    const facilities = await listFacilities();
    const counts = await Promise.all(facilities.map((one) => listWarehouses(one.id)));
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Instalaciones</h1>
            <p>Cada instalación tiene su terreno marcado en el mapa y, dentro, sus almacenes.
               Cada usuario trabaja en una instalación.</p>
        </div></header>
        <section class="card">
            <div class="form-actions">
                <button type="button" class="btn btn-primary" data-btn-icon="plus" id="facilityNew">Nueva instalación</button>
                <button type="button" class="btn btn-ghost" data-btn-icon="refresh" id="facilityReset">Restaurar el ejemplo</button>
            </div>
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>Código</th><th>Nombre</th><th>Ciudad</th><th class="numeric">Almacenes</th>
                    <th class="numeric">Superficie</th><th></th></tr></thead>
                <tbody>${facilities.map((one, index) => `
                    <tr data-id="${escapeHtml(one.id)}">
                        <td><strong>${escapeHtml(one.code)}</strong></td>
                        <td>${escapeHtml(one.name)}${one.is_sample ? ' <span class="badge badge-info">ejemplo</span>' : ''}</td>
                        <td>${escapeHtml(one.city)}</td>
                        <td class="numeric">${counts[index].length}</td>
                        <td class="numeric">${one.area_m2 ? squareMetres(one.area_m2) : '<span class="muted">sin terreno</span>'}</td>
                        <td class="row-actions">
                            <button type="button" class="btn-icon open" data-tip="Abrir el plano" aria-label="Abrir el plano">${icon('play')}</button>
                            <button type="button" class="btn-icon edit" data-tip="Corregir" aria-label="Corregir">${icon('edit')}</button>
                        </td>
                    </tr>`).join('') || '<tr class="empty-row"><td colspan="6">Todavía no hay instalaciones.</td></tr>'}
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

        const pinOf = () => ({ lat: numberOf(form, 'lat', NaN), lng: numberOf(form, 'lng', NaN) });
        siteMap = mountSiteMap(form.querySelector('#siteMap'), {
            pin: facility ? { lat: facility.lat, lng: facility.lng } : null,
            boundary: facility?.boundary || [],
            onPin: ({ lat, lng }) => {
                form.elements.lat.value = lat.toFixed(7);
                form.elements.lng.value = lng.toFixed(7);
            },
            onOutline: show
        });

        form.querySelector('#locate').addEventListener('click', () => {
            const { lat, lng } = pinOf();
            if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
                notify('Escribe una latitud y una longitud válidas.', 'error');
                return;
            }
            siteMap.locate(lat, lng);
        });
        form.querySelector('#startOutline').addEventListener('click', () => {
            const count = numberOf(form, 'vertices', 0);
            if (!Number.isInteger(count) || count < MIN_VERTICES || count > MAX_VERTICES) {
                notify(`La cantidad de vértices va de ${MIN_VERTICES} a ${MAX_VERTICES}.`, 'error');
                return;
            }
            siteMap.start(count);
        });
        form.querySelector('#undoVertex').addEventListener('click', () => siteMap.undo());
        form.querySelector('#facilityCancel').addEventListener('click', closeEditor);
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!form.reportValidity()) return;
            if (!outline.closed || outline.points.length !== numberOf(form, 'vertices', 0)) {
                notify('Marca en el mapa todos los vértices del terreno antes de guardar.', 'error');
                return;
            }
            const measures = measure(outline.points);
            if (!measures.valid) {
                notify(OUTLINE_PROBLEMS[measures.reason], 'error');
                return;
            }
            const data = Object.fromEntries(FIELDS.map(([key, , type]) =>
                [key, type === 'number' ? numberOf(form, key, null) : form.elements[key].value.trim()]));
            await saveFacility({ ...(facility || {}), ...data, boundary: outline.points });
            notify('Instalación guardada.', 'success');
            closeEditor();
            await mountFacilities(host, { go });
        });
        form.scrollIntoView({ behavior: 'smooth', block: 'start' });
        siteMap.refresh();
    };

    host.querySelector('#facilityNew').addEventListener('click', () => openEditor(null));
    host.querySelector('#facilityReset').addEventListener('click', async () => {
        closeEditor();
        await resetSample();
        notify('Se restauró la instalación de ejemplo.', 'success');
        await mountFacilities(host, { go });
    });
    host.querySelector('tbody').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        const facility = facilities.find((one) => one.id === row.dataset.id);
        if (event.target.closest('.edit')) openEditor(facility);
        if (event.target.closest('.open')) {
            selection.facility = facility.id;
            go('plan');
        }
    });
}
