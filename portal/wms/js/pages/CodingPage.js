/**
 * Coding: how the client codes its locations (Rafael, 14-nov-2026). The
 * warehouse code is written with each warehouse; here go the prefix of the
 * aisles and of the levels, the separator between the parts, and the kinds
 * of element with their letter. The numbers are sequential. Once one of the
 * client's warehouses is in use its labels are printed: the coding and the
 * letters no longer change.
 */
import { errorText } from '../services/WmsService.js';
import { coding, elementTypes, saveCoding, saveElementType } from '../store.js';
import { escapeHtml, icon, notify } from '../ui.js';

const SEPARATORS = [['', 'Sin separador'], ['-', 'Guion ( - )'], ['.', 'Punto ( . )'],
                    ['_', 'Guion bajo ( _ )'], ['/', 'Barra ( / )']];
const PREFIX = '[A-Za-z]{1,5}';

/** A location code as the coding would write it: A1-P3-R5-N2. */
function example(current, letter) {
    return ['A1', `${current.aisle_prefix}3`, `${letter}5`, `${current.level_prefix}2`]
        .join(current.separator);
}

function codingMarkup(current, letter) {
    const lock = current.locked ? 'disabled' : '';
    return `
        <form class="card" id="codingForm" novalidate>
            <h3>Ubicaciones</h3>
            ${current.locked ? '<p class="muted">Hay un almacén en uso: sus etiquetas ya están impresas y la codificación no cambia.</p>' : ''}
            <div class="field-row">
                <label class="field"><span>Prefijo de pasillo</span>
                    <input name="aisle_prefix" value="${escapeHtml(current.aisle_prefix)}" maxlength="5"
                           pattern="${PREFIX}" required ${lock}></label>
                <label class="field"><span>Prefijo de nivel</span>
                    <input name="level_prefix" value="${escapeHtml(current.level_prefix)}" maxlength="5"
                           pattern="${PREFIX}" required ${lock}></label>
                <label class="field"><span>Separador</span>
                    <select name="separator" ${lock}>${SEPARATORS.map(([value, label]) =>
                        `<option value="${escapeHtml(value)}" ${value === current.separator ? 'selected' : ''}>${label}</option>`).join('')}
                    </select></label>
            </div>
            <p>Así queda una ubicación: <span class="code" id="codingExample">${escapeHtml(example(current, letter))}</span>
               <span class="muted small">(almacén A1, pasillo 3, elemento 5, nivel 2)</span></p>
            ${current.locked ? '' : `<div class="form-actions">
                <button type="submit" class="btn btn-save" data-btn-icon="check">Guardar</button></div>`}
        </form>`;
}

function typesMarkup(types, locked) {
    return `
        <section class="card">
            <h3>Tipos de elemento</h3>
            <p class="muted small">La letra de cada tipo va en el código de sus elementos${locked ? '; con un almacén en uso ya no cambia' : ''}.</p>
            <div class="table-wrapper"><table class="data-table" id="typesTable">
                <thead><tr><th>Tipo</th><th>Nombre</th><th>Letra</th><th>Color</th><th>Niveles</th><th></th></tr></thead>
                <tbody>${types.map((one) => `
                    <tr data-id="${escapeHtml(one.element_type_id)}">
                        <td><strong>${escapeHtml(one.code)}</strong>${one.is_pivot ? ' <span class="badge badge-muted">pivote</span>' : ''}</td>
                        <td><input name="name" value="${escapeHtml(one.name)}" maxlength="60" aria-label="Nombre"></td>
                        <td><input name="code_letter" value="${escapeHtml(one.code_letter)}" maxlength="2" size="3"
                                   aria-label="Letra" ${locked ? 'readonly' : ''}></td>
                        <td><input type="color" name="color" value="${escapeHtml(one.color)}" aria-label="Color"></td>
                        <td>${one.has_levels ? 'Sí' : 'No'}</td>
                        <td class="row-actions"><button type="button" class="btn-icon save" data-tip="Guardar"
                            aria-label="Guardar">${icon('check')}</button></td>
                    </tr>`).join('')}
                </tbody>
            </table></div>
            <form id="typeForm" class="panel-form" novalidate>
                <p class="panel-label">Nuevo tipo</p>
                <div class="field-row">
                    <label class="field"><span>Código</span><input name="code" maxlength="20" placeholder="MEZZANINE"
                        pattern="[A-Za-z0-9_]{1,20}" required></label>
                    <label class="field"><span>Nombre</span><input name="name" maxlength="60" placeholder="Entrepiso" required></label>
                    <label class="field"><span>Letra</span><input name="code_letter" maxlength="2" placeholder="M"
                        pattern="[A-Za-z]{1,2}" required></label>
                    <label class="field"><span>Color</span><input type="color" name="color" value="#445566"></label>
                    <label class="field"><span>¿Tiene niveles?</span>
                        <select name="has_levels"><option value="true">Sí</option><option value="false">No</option></select></label>
                </div>
                <div class="form-actions"><button type="submit" class="btn btn-primary" data-btn-icon="plus">Agregar tipo</button></div>
            </form>
        </section>`;
}

export async function mountCoding(host, { go, view }) {
    const [current, types] = await Promise.all([coding(), elementTypes()]);
    const letter = (types.find((one) => one.has_levels) || types[0] || { code_letter: 'R' }).code_letter;
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Codificación</h1>
            <p>Cada empresa codifica sus ubicaciones a su manera: el código de cada almacén se escribe con el
               almacén; aquí van los prefijos, el separador y la letra de cada tipo de elemento. Los números
               son secuenciales.</p>
        </div></header>
        ${codingMarkup(current, letter)}
        ${typesMarkup(types, current.locked)}`;
    const reload = () => mountCoding(host, { go, view });

    const form = host.querySelector('#codingForm');
    const read = () => ({
        aisle_prefix: form.elements.aisle_prefix.value.trim().toUpperCase(),
        level_prefix: form.elements.level_prefix.value.trim().toUpperCase(),
        separator: form.elements.separator.value
    });
    form.addEventListener('input', () => {
        host.querySelector('#codingExample').textContent = example(read(), letter);
    });
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        try {
            await saveCoding(read());
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: la codificación no cambió.'), 'error');
            return;
        }
        notify('Codificación guardada.', 'success');
        await reload();
    });

    host.querySelector('#typesTable tbody').addEventListener('click', async (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row || !event.target.closest('.save')) return;
        const field = (name) => row.querySelector(`[name="${name}"]`).value.trim();
        try {
            await saveElementType({ element_type_id: Number(row.dataset.id), name: field('name'),
                                    code_letter: field('code_letter').toUpperCase(), color: field('color') });
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el tipo no cambió.'), 'error');
            return;
        }
        notify('Tipo guardado.', 'success');
        await reload();
    });

    const typeForm = host.querySelector('#typeForm');
    typeForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!typeForm.reportValidity()) return;
        const value = (name) => typeForm.elements[name].value.trim();
        try {
            await saveElementType({ code: value('code').toUpperCase(), name: value('name'),
                                    code_letter: value('code_letter').toUpperCase(), color: value('color'),
                                    has_levels: value('has_levels') === 'true', is_pivot: false });
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el tipo no se agregó.'), 'error');
            return;
        }
        notify('Tipo agregado.', 'success');
        await reload();
    });
}
