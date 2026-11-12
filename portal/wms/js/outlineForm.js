/**
 * What the pages that mark an outline share — the ground of a facility and
 * the walls of a warehouse: how many vertices it has, the line that says
 * what to do next, and what is measured once it is closed.
 */
import { MIN_VERTICES, measure } from './geo.js';
import { metres, squareMetres } from './ui.js';

export const MAX_VERTICES = 50;

/** Why an outline cannot be saved, as the user reads it. */
export const OUTLINE_PROBLEMS = {
    TOO_FEW_VERTICES: 'Hacen falta al menos tres vértices.',
    CROSSES_ITSELF: 'Los lados se cruzan: mueve o vuelve a marcar los vértices.',
    NO_SURFACE: 'Los vértices no encierran una superficie.',
    OUTSIDE_SITE: 'El almacén se sale del terreno de la instalación.',
    OVERLAPS: 'El almacén pisa a otro: pueden compartir una pared, no el piso.',
    INCOMPLETE: 'Marca en el mapa todos los vértices antes de guardar.'
};

/** The vertex count field and the buttons that mark the outline. */
export function verticesMarkup(count, startLabel) {
    return `
        <div class="field-row">
            <label class="field"><span>Cantidad de vértices</span>
                <input type="number" name="vertices" min="${MIN_VERTICES}" max="${MAX_VERTICES}" step="1"
                       value="${count || ''}" required></label>
            <div class="form-actions">
                <button type="button" class="btn btn-primary" data-btn-icon="plus" id="startOutline">${startLabel}</button>
                <button type="button" class="btn btn-ghost" data-btn-icon="undo" id="undoVertex">Deshacer el último vértice</button>
            </div>
        </div>
        <p class="site-status" id="outlineStatus"></p>`;
}

export function statusText({ points, expected, closed }) {
    if (!expected) return 'Escribe cuántos vértices tiene y pulsa el botón para marcarlos en el mapa.';
    if (!closed) return `Haz clic en el mapa para marcar el vértice ${points.length + 1} de ${expected}.`;
    return 'Contorno cerrado. Puedes arrastrar cualquier vértice para ajustarlo.';
}

/** Surface, perimeter and sides of a closed outline, or why it is not valid. */
export function measuresMarkup(outline, problem = null) {
    if (!outline.closed) {
        return '<p class="muted">La superficie, el perímetro y los lados aparecen al cerrar el contorno.</p>';
    }
    const measures = measure(outline.points);
    const reason = measures.valid ? problem : measures.reason;
    const rounded = (value) => metres(Math.round(value * 10) / 10);
    return `
        ${reason ? `<p class="site-problem">${OUTLINE_PROBLEMS[reason]}</p>` : ''}
        ${measures.sides_m.length ? `
        <dl class="site-figures">
            <div><dt>Superficie</dt><dd>${squareMetres(measures.area_m2)}</dd></div>
            <div><dt>Perímetro</dt><dd>${rounded(measures.perimeter_m)}</dd></div>
            <div><dt>Ancho × largo</dt><dd>${metres(Math.round(measures.width_m))} × ${metres(Math.round(measures.length_m))}</dd></div>
        </dl>
        <p class="panel-label">Lados</p>
        <ol class="site-sides">${measures.sides_m.map((side, index) => `
            <li><span>${index + 1} → ${(index + 1) % measures.sides_m.length + 1}</span>
                <strong>${rounded(side)}</strong></li>`).join('')}
        </ol>` : ''}`;
}

/**
 * Wires the vertex controls of `form` to the map: «start» asks for a count
 * within bounds, «undo» takes the last vertex back.
 */
export function wireVertexControls(form, siteMap, notify) {
    form.querySelector('#startOutline').addEventListener('click', () => {
        const count = Number(form.elements.vertices.value);
        if (!Number.isInteger(count) || count < MIN_VERTICES || count > MAX_VERTICES) {
            notify(`La cantidad de vértices va de ${MIN_VERTICES} a ${MAX_VERTICES}.`, 'error');
            return;
        }
        siteMap.start(count);
    });
    form.querySelector('#undoVertex').addEventListener('click', () => siteMap.undo());
}

/** Whether the outline is closed with the vertices asked for. */
export const isComplete = (outline, form) =>
    outline.closed && outline.points.length === Number(form.elements.vertices.value);
