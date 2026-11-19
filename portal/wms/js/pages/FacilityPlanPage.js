/**
 * The facility's plan: its warehouses, each marked vertex by vertex inside
 * the ground already outlined, over the satellite image so the walls of the
 * buildings that already stand can be followed. A warehouse may lean on the
 * border of the ground and share a wall with another, never floor. Each save
 * is a version of the plan (its history). «Abrir» goes down a level, to the
 * warehouse's own layout. Its code is the client's own, changed only while
 * it is being built. A warehouse being built is deleted at once with
 * everything inside; once in use it stays, and goes back to being built
 * only empty, its kárdex archived.
 */
import { placementProblem } from '../geo.js';
import {
    isComplete, measuresMarkup, OUTLINE_PROBLEMS, statusText, verticesMarkup, wireVertexControls
} from '../outlineForm.js';
import { mountSiteMap } from '../siteMap.js';
import { WmsService, errorText } from '../services/WmsService.js';
import {
    backToBuilding, listFacilities, listWarehouses, putInUse, removeWarehouse, saveWarehouse
} from '../store.js';
import {
    escapeHtml, guardLeave, metres, notify, numberOf, selection, squareMetres
} from '../ui.js';

const shapesOf = (facility, warehouses, selectedId) => [
    { id: facility.id, kind: 'site', points: facility.boundary },
    ...warehouses.filter((one) => one.boundary).map((one) => ({
        id: one.id, points: one.boundary,
        kind: one.id === selectedId ? 'selected' : one.sale === false ? 'noSale' : 'warehouse',
        label: one.sale === false ? `${one.code} · sin venta` : one.code
    }))
];

function listMarkup(warehouses, selectedId) {
    return `
        <div class="form-actions">
            <button type="button" class="btn btn-primary btn-small" data-btn-icon="plus" id="newWarehouse">Nuevo almacén</button>
        </div>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Código</th><th>Nombre</th><th>Estado</th><th class="numeric">Superficie</th></tr></thead>
            <tbody>${warehouses.map((one) => `
                <tr data-id="${escapeHtml(one.id)}" class="${one.id === selectedId ? 'is-selected' : ''}">
                    <td><strong>${escapeHtml(one.code)}</strong></td>
                    <td>${escapeHtml(one.name)}</td>
                    <td>${statusBadge(one)}</td>
                    <td class="numeric">${one.area_m2 ? `${Math.round(one.area_m2).toLocaleString('es-BO')} m²` : '—'}</td>
                </tr>`).join('') || '<tr class="empty-row"><td colspan="4">Todavía no hay almacenes.</td></tr>'}
            </tbody>
        </table></div>`;
}

const statusBadge = (item) => (item.in_use ? '<span class="badge badge-info">en uso</span>'
    : '<span class="badge badge-warn">en construcción</span>');

function detailMarkup(item) {
    if (!item) return '<p class="muted">Selecciona un almacén en el mapa o en la lista para ver sus datos.</p>';
    return `
        <h3>${escapeHtml(item.code)} · ${escapeHtml(item.name)} ${statusBadge(item)}</h3>
        <dl class="site-figures">
            <div><dt>Superficie</dt><dd>${item.area_m2 ? squareMetres(item.area_m2) : '—'}</dd></div>
            <div><dt>Perímetro</dt><dd>${item.perimeter_m ? metres(Math.round(item.perimeter_m * 10) / 10) : '—'}</dd></div>
            <div><dt>Alto</dt><dd>${metres(item.height_m)}</dd></div>
            <div><dt>Vértices</dt><dd>${item.boundary ? item.boundary.length : '—'}</dd></div>
        </dl>
        <div class="vender-match${item.vender_code ? '' : ' is-missing'}">
            <p class="panel-label">Almacén en VENDER</p>
            ${item.vender_code ? `<p>Id <strong>${item.vender_id}</strong> · código <strong>${escapeHtml(item.vender_code)}</strong>
                · ${escapeHtml(item.vender_description || '')}${item.sale ? '' : ' · <span class="badge badge-warn">sin venta</span>'}</p>`
                : '<p>Sin asociar: asócialo con su almacén de VENDER para ponerlo en uso y recibir ingresos y salidas.</p>'}
            <button type="button" class="btn btn-secondary btn-small" data-btn-icon="edit" id="matchWarehouse">${
                item.vender_code ? 'Cambiar asociación' : 'Asociar con VENDER'}</button>
            <div id="matchForm"></div>
        </div>
        <div class="form-actions">
            <button type="button" class="btn btn-primary btn-small" data-btn-icon="play" id="openWarehouse">Abrir almacén</button>
            <button type="button" class="btn btn-secondary btn-small" data-btn-icon="edit" id="editWarehouse">Corregir</button>
            ${item.in_use ? `
            <button type="button" class="btn btn-cancel btn-small" data-btn-icon="refresh" id="buildWarehouse">Volver a construcción</button>` : `
            <button type="button" class="btn btn-save btn-small" data-btn-icon="check" id="useWarehouse">Poner en uso</button>
            <button type="button" class="btn btn-delete btn-small" data-btn-icon="trash" id="removeWarehouse">Eliminar almacén</button>`}
        </div>
        <div id="warehouseConfirm"></div>`;
}

/** VENDER's warehouses this one can be: those no other warehouse already is. */
function venderOptions(item, venders) {
    const free = venders.filter((one) => !one.warehouse_id || String(one.warehouse_id) === item?.id);
    return `<option value="">Sin asociar</option>${free.map((one) => `<option value="${one.vender_warehouse_id}"
        ${one.vender_warehouse_id === item?.vender_warehouse_id ? 'selected' : ''}>Id ${one.vender_id} · código
        ${escapeHtml(one.code)} · ${escapeHtml(one.description)}${one.sale ? '' : ' (sin venta)'}</option>`).join('')}`;
}

function matchMarkup(item, venders) {
    if (!venders.length) {
        return '<p class="site-problem">VENDER todavía no envió sus almacenes: llegan con sus proveedores y su catálogo.</p>';
    }
    return `
        <form id="venderForm" class="panel-form" novalidate>
            <label class="field"><span>Almacén de VENDER</span>
                <select name="vender_warehouse_id">${venderOptions(item, venders)}</select></label>
            <p class="muted small">Los ingresos y salidas de VENDER llegan con el código de su almacén: así se sabe
               que van a este. El código de ${escapeHtml(item.code)} no cambia.</p>
            <div class="form-actions">
                <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="matchCancel">Cancelar</button>
                <button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Guardar</button>
            </div>
        </form>`;
}

function formMarkup(item) {
    return `
        <form id="warehouseForm" class="panel-form" novalidate>
            <h3>${item ? `Corregir ${escapeHtml(item.code)}` : 'Nuevo almacén'}</h3>
            <label class="field"><span>Código</span>
                <input name="code" value="${escapeHtml(item?.code || '')}" placeholder="A1" maxlength="10"
                       pattern="[A-Za-z0-9]{1,10}" autocapitalize="characters" required
                       ${item?.in_use ? 'readonly title="Está en uso: su código ya no cambia."' : ''}></label>
            <p class="muted small">Letras y números, sin espacios, hasta 10. Empieza el código de cada ubicación
               del almacén${item?.in_use ? '; en uso ya no cambia' : ' y cambia sólo mientras está en construcción'}.</p>
            <label class="field"><span>Nombre</span>
                <input name="name" value="${escapeHtml(item?.name || '')}" placeholder="Producto terminado" required></label>
            <label class="field"><span>Alto (m)</span>
                <input type="number" name="height_m" step="0.1" min="1" value="${item?.height_m ?? ''}" required></label>
            ${verticesMarkup(item?.boundary?.length, 'Marcar el almacén')}
            <div id="warehouseMeasures"></div>
            <label class="field"><span>Motivo del cambio (opcional)</span>
                <input name="note" maxlength="200"></label>
            <div class="form-actions">
                <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="cancelWarehouse">Cancelar</button>
                <button type="submit" class="btn btn-save btn-small" data-btn-icon="check">Guardar</button>
            </div>
        </form>`;
}

export async function mountFacilityPlan(host, { go, view }) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => one.id === selection.facility) || facilities[0];
    if (!facility) {
        host.innerHTML = '<div class="card"><p>Primero crea una instalación.</p></div>';
        return;
    }
    selection.facility = facility.id;
    if (!facility.area_m2) {
        host.innerHTML = `<div class="card"><p>Marca primero el terreno de <strong>${escapeHtml(facility.name)}</strong>
            en Instalaciones: los almacenes se dibujan dentro de él.</p>
            <div class="form-actions"><button type="button" class="btn btn-primary" data-btn-icon="pin" id="toFacilities">Ir a Instalaciones</button></div></div>`;
        host.querySelector('#toFacilities').addEventListener('click', () => go('facilities'));
        return;
    }

    let warehouses = await listWarehouses(facility.id);
    let selectedId = warehouses.some((one) => one.id === selection.warehouse) ? selection.warehouse : null;
    let editing = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>${escapeHtml(facility.name)}</h1>
            <p>Terreno de ${squareMetres(facility.area_m2)}. Marca cada almacén siguiendo sus paredes en la imagen:
               puede apoyarse en el borde del terreno y compartir una pared con otro, nunca el piso.</p>
        </div></header>
        <div class="plan-layout is-site">
            <section class="card plan-card"><div class="site-map site-map-tall" id="siteMap"></div></section>
            <aside class="card plan-panel" id="planPanel"></aside>
        </div>`;

    const panel = host.querySelector('#planPanel');
    guardLeave(view, () => Boolean(editing));
    // The map reports the outline being marked to the form that is open.
    let listen = () => {};
    const siteMap = mountSiteMap(host.querySelector('#siteMap'), {
        shapes: shapesOf(facility, warehouses, selectedId),
        onOutline: (next) => listen(next),
        onShape: (id) => {
            if (editing) return;
            selectedId = id;
            selection.warehouse = id;
            paint();
        }
    });

    function paint() {
        siteMap.setShapes(shapesOf(facility, warehouses.filter((one) => one.id !== editing?.id), selectedId));
        if (editing) return;
        const item = warehouses.find((one) => one.id === selectedId) || null;
        panel.innerHTML = `${listMarkup(warehouses, selectedId)}<div class="panel-detail">${detailMarkup(item)}</div>`;
        panel.querySelector('#newWarehouse').addEventListener('click', () => edit(null));
        panel.querySelector('tbody').addEventListener('click', (event) => {
            const row = event.target.closest('tr[data-id]');
            if (!row) return;
            selectedId = row.dataset.id;
            selection.warehouse = selectedId;
            siteMap.fit(warehouses.find((one) => one.id === selectedId).boundary);
            paint();
        });
        if (!item) return;
        panel.querySelector('#openWarehouse').addEventListener('click', () => {
            selection.warehouse = item.id;
            go('warehouse');
        });
        panel.querySelector('#editWarehouse').addEventListener('click', () => edit(item));
        panel.querySelector('#matchWarehouse').addEventListener('click', () => match(item));
        if (item.in_use) {
            panel.querySelector('#buildWarehouse').addEventListener('click', () => confirmStep(item, {
                text: `${escapeHtml(item.code)} vuelve a construcción sólo si está vacío, sin productos ni nada apartado
                       para un pedido. Sus movimientos pasan al histórico y siguen en su kárdex.`,
                button: '<button type="button" class="btn btn-cancel btn-small" data-btn-icon="refresh" id="confirmYes">Volver a construcción</button>',
                run: () => build(item)
            }));
            return;
        }
        panel.querySelector('#useWarehouse').addEventListener('click', () => confirmStep(item, {
            text: `Al ponerlo en uso, ${escapeHtml(item.code)} ya no se elimina ni cambia su código, no se quitan los
                   elementos con productos o con historial, y desde ahí todo cambio queda en el historial.`,
            button: '<button type="button" class="btn btn-save btn-small" data-btn-icon="check" id="confirmYes">Poner en uso</button>',
            run: () => use(item)
        }));
        panel.querySelector('#removeWarehouse').addEventListener('click', () => confirmStep(item, {
            text: `Se elimina ${escapeHtml(item.code)} con todo lo que tiene dentro: pasillos, elementos, los productos
                   ubicados en las pruebas y sus movimientos. No se puede deshacer.`,
            button: '<button type="button" class="btn btn-delete btn-small" data-btn-icon="trash" id="confirmYes">Eliminar</button>',
            run: () => remove(item)
        }));
    }

    /** Asks in the panel before a step that does not go back. */
    function confirmStep(item, { text, button, run }) {
        const box = panel.querySelector('#warehouseConfirm');
        box.innerHTML = `<div class="panel-form"><p>${text}</p>
            <div class="form-actions">
                <button type="button" class="btn btn-cancel btn-small" data-btn-icon="close" id="confirmNo">Cancelar</button>
                ${button}
            </div></div>`;
        box.querySelector('#confirmNo').addEventListener('click', () => { box.innerHTML = ''; });
        box.querySelector('#confirmYes').addEventListener('click', run);
    }

    /** Runs a change on the service; the list is read again either way. */
    async function change(action, fallback) {
        try {
            return await action();
        } catch (error) {
            notify(errorText(error, fallback), 'error');
            return null;
        } finally {
            warehouses = await listWarehouses(facility.id);
        }
    }

    async function remove(item) {
        const removed = await change(() => removeWarehouse(item.id), 'El servicio no respondió: el almacén sigue.');
        if (removed) {
            notify(`${item.code} eliminado con todo lo que tenía dentro.`, 'success');
            selectedId = null;
        }
        paint();
    }

    async function build(item) {
        const built = await change(() => backToBuilding(item.id), 'El servicio no respondió: el almacén sigue en uso.');
        if (built) notify(`${item.code} está otra vez en construcción.`, 'success');
        paint();
    }

    async function use(item) {
        const used = await change(() => putInUse(item.id), 'El servicio no respondió: el almacén sigue en construcción.');
        if (used) notify(`${item.code} está en uso.`, 'success');
        paint();
    }

    /** Matches the warehouse to one of the warehouses VENDER sent. */
    async function match(item) {
        const box = panel.querySelector('#matchForm');
        const venders = await WmsService.listVenderWarehouses().then((answer) => answer.items, () => []);
        box.innerHTML = matchMarkup(item, venders);
        const form = box.querySelector('#venderForm');
        if (!form) return;
        form.querySelector('#matchCancel').addEventListener('click', () => { box.innerHTML = ''; });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const chosen = Number(form.elements.vender_warehouse_id.value) || null;
            const saved = await change(() => WmsService.matchVenderWarehouse(item.id, { vender_warehouse_id: chosen }),
                                       'El servicio no respondió: la asociación no se guardó.');
            if (saved) notify(chosen ? `${item.code} quedó asociado con el almacén ${saved.vender_code} de VENDER.`
                : `${item.code} quedó sin asociar.`, 'success');
            paint();
        });
    }

    async function edit(item) {
        editing = item || { id: null };
        paint();
        panel.innerHTML = formMarkup(item);
        const form = panel.querySelector('#warehouseForm');
        const status = form.querySelector('#outlineStatus');
        const figures = form.querySelector('#warehouseMeasures');
        const others = warehouses.filter((one) => one.id !== item?.id && one.boundary).map((one) => one.boundary);
        let outline = { points: [], expected: 0, closed: false };
        const problemOf = (current) => (current.closed ? placementProblem(current.points, facility.boundary, others) : null);
        const show = (next) => {
            outline = next;
            status.textContent = statusText(outline);
            figures.innerHTML = measuresMarkup(outline, problemOf(outline));
        };
        listen = show;
        siteMap.edit(item?.boundary || []);
        wireVertexControls(form, siteMap, notify);

        const finish = () => {
            editing = null;
            listen = () => {};
            siteMap.edit([]);
            paint();
        };
        form.querySelector('#cancelWarehouse').addEventListener('click', finish);
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!form.reportValidity()) return;
            if (!isComplete(outline, form)) {
                notify(OUTLINE_PROBLEMS.INCOMPLETE, 'error');
                return;
            }
            const problem = placementProblem(outline.points, facility.boundary, others);
            if (problem) {
                notify(OUTLINE_PROBLEMS[problem], 'error');
                return;
            }
            const done = window.SD_UI.setButtonBusy(form.querySelector('[type="submit"]'), 'Guardando…');
            const saved = await change(() => saveWarehouse(facility.id, {
                id: item?.id, code: form.elements.code.value.trim().toUpperCase(),
                name: form.elements.name.value.trim(),
                height_m: numberOf(form, 'height_m', 1), boundary: outline.points
            }, form.elements.note.value.trim()), 'El servicio no respondió: el almacén no se guardó.');
            done();
            if (!saved) return;
            notify(`${saved.code} guardado: queda una versión nueva del plano.`, 'success');
            selectedId = saved.id;
            selection.warehouse = saved.id;
            finish();
        });
    }

    paint();
    siteMap.refresh();
}
