/**
 * The doors and windows of a warehouse's layout: the tool that adds one on
 * a wall and the panel that corrects the one selected. Every measure is
 * asked for: width and height, and for a window how high its sill is.
 */
import { OPENING_DEFAULTS, OPENING_KINDS, wallOf } from '../planOpenings.js';
import { escapeHtml, metres, numberOf } from '../ui.js';

/** The walls to choose from, each with its length. */
function wallOptions(outline, chosen) {
    return outline.map((_, index) => {
        const side = wallOf(outline, index + 1);
        return side ? `<option value="${index + 1}" ${index + 1 === chosen ? 'selected' : ''}>Pared ${index + 1}
            · ${metres(Math.round(side.length * 10) / 10)}</option>` : '';
    }).join('');
}

const kindOptions = (chosen) => Object.entries(OPENING_KINDS).map(([id, label]) =>
    `<option value="${id}" ${id === chosen ? 'selected' : ''}>${label}</option>`).join('');

/** The measures of an opening: width and height, and the sill only for a window. */
const measureFields = (opening) => `
    <label class="field"><span>Ancho (m)</span><input type="number" name="width_m" step="0.05" min="0.3"
        value="${opening.width_m}" required></label>
    <label class="field"><span>Alto (m)</span><input type="number" name="height_m" step="0.05" min="0.3"
        value="${opening.height_m}" required></label>
    <label class="field" data-sill ${opening.kind === 'WINDOW' ? '' : 'hidden'}><span>Alféizar (m)</span>
        <input type="number" name="sill_m" step="0.05" min="0" value="${opening.sill_m ?? OPENING_DEFAULTS.WINDOW.sill_m}"></label>`;

/** The tool that adds a door or window: its kind, wall and measures. */
export function openingToolMarkup(outline) {
    const first = { kind: 'LOADING_DOOR', ...OPENING_DEFAULTS.LOADING_DOOR };
    return `
        <form id="addOpening" class="tool-group" novalidate>
            <p class="tool-title">Nueva puerta o ventana</p>
            <label class="field"><span>Tipo</span><select name="kind">${kindOptions(first.kind)}</select></label>
            <label class="field"><span>Pared</span><select name="wall">${wallOptions(outline, 1)}</select></label>
            ${measureFields(first)}
            <label class="field"><span>Nombre</span><input name="name" maxlength="60" placeholder="Carga 1, Oficina…"></label>
            <button type="submit" class="btn btn-secondary" data-btn-icon="plus">Agregar</button>
            <p class="muted small">Cada pared lleva su número en el plano. Arrastra la puerta o ventana a lo largo de su
               pared para ubicarla; las puertas de carga dan la prioridad de los pasillos.</p>
        </form>`;
}

/** The panel of the opening selected: its kind, name, wall, where it starts and its measures. */
export function openingPanelMarkup(opening, outline) {
    return `
        <form id="openingForm" class="panel-form" novalidate>
            <h3>${escapeHtml(opening.name || OPENING_KINDS[opening.kind])}
                <span class="badge badge-info">${OPENING_KINDS[opening.kind]}</span></h3>
            <div class="field-row">
                <label class="field"><span>Tipo</span><select name="kind">${kindOptions(opening.kind)}</select></label>
                <label class="field"><span>Nombre</span><input name="name" maxlength="60" value="${escapeHtml(opening.name)}"></label>
            </div>
            <div class="field-row">
                <label class="field"><span>Pared</span><select name="wall">${wallOptions(outline, opening.wall)}</select></label>
                <label class="field"><span>Desde el vértice ${opening.wall} (m)</span><input type="number" name="offset_m"
                    step="0.05" min="0" value="${opening.offset_m}"></label>
            </div>
            <div class="field-row">${measureFields(opening)}</div>
            <div class="form-actions">
                <button type="submit" class="btn btn-secondary btn-small" data-btn-icon="check">Aplicar</button>
                <button type="button" class="btn btn-delete btn-small" data-btn-icon="trash" id="removeOpening">Quitar</button>
            </div>
        </form>`;
}

/** Shows the sill only for a window, and proposes a kind's usual measures when it changes. */
export function bindKind(form, proposeSizes) {
    const kind = form.elements.kind;
    kind.addEventListener('change', () => {
        form.querySelector('[data-sill]').hidden = kind.value !== 'WINDOW';
        if (!proposeSizes) return;
        const sizes = OPENING_DEFAULTS[kind.value];
        form.elements.width_m.value = sizes.width_m;
        form.elements.height_m.value = sizes.height_m;
        if (sizes.sill_m !== null) form.elements.sill_m.value = sizes.sill_m;
    });
}

/** What a form says of an opening, over what it was. */
export function openingFrom(form, base) {
    const kind = form.elements.kind.value;
    return {
        ...base, kind, name: form.elements.name.value.trim(),
        wall: Number(form.elements.wall.value),
        offset_m: form.elements.offset_m ? numberOf(form, 'offset_m', base.offset_m) : base.offset_m,
        width_m: numberOf(form, 'width_m', base.width_m),
        height_m: numberOf(form, 'height_m', base.height_m),
        sill_m: kind === 'WINDOW' ? numberOf(form, 'sill_m', OPENING_DEFAULTS.WINDOW.sill_m) : null
    };
}
