/**
 * Generar layout base: for a warehouse being built, the WMS proposes
 * parallel aisles with rows of one kind of element back to back, keeping
 * free the room along the walls and in front of each loading door. The
 * proposal goes into the editor in place of whatever was inside (the page
 * warns first): the user adjusts it (other kinds, sizes, places) and saves
 * it like any layout.
 */
import { escapeHtml, numberOf } from '../ui.js';

// What the form starts with: the user writes the real measures.
const START = { aisle_width_m: 3, wall_margin_m: 1, staging_depth_m: 6 };

/** The form, the rows' kind proposed from the racks when the client has them. */
export function generatorMarkup(types) {
    const rack = types.find((one) => one.code === 'RACK') || types.find((one) => one.has_levels) || types[0];
    return `
        <form id="generateLayout" class="tool-group generator" novalidate>
            <p class="tool-title">Generar layout base</p>
            <p class="muted small generator-note">El WMS propone pasillos paralelos con filas espalda con espalda,
               dejando libre el margen junto a las paredes y la zona de descarga frente a cada puerta de carga. La
               propuesta reemplaza lo que hay adentro y queda en el plano para ajustarla; no se guarda hasta que la
               guardes.</p>
            <label class="field"><span>Elemento de las filas</span><select name="type">${types.map((one) => `
                <option value="${escapeHtml(one.code)}" ${one.code === rack.code ? 'selected' : ''}>${escapeHtml(one.name)}</option>`).join('')}</select></label>
            <label class="field"><span>Ancho (m)</span><input type="number" name="element_width_m" step="0.1" min="0.3"
                value="${rack.default_size.width_m}" required></label>
            <label class="field"><span>Fondo (m)</span><input type="number" name="element_depth_m" step="0.1" min="0.3"
                value="${rack.default_size.length_m}" required></label>
            <label class="field"><span>Niveles</span><input type="number" name="levels" min="1" max="12"
                value="${rack.default_levels}" required></label>
            <label class="field"><span>Alto por nivel (m)</span><input type="number" name="level_height_m" step="0.05"
                min="0.1" value="${rack.default_level_height_m}" required></label>
            <label class="field"><span>Palets por nivel</span><input type="number" name="capacity_pallets" min="0" value="2"></label>
            <label class="field"><span>Peso máx. (kg)</span><input type="number" name="capacity_weight_kg" min="0"></label>
            <label class="field"><span>Ancho de pasillo (m)</span><input type="number" name="aisle_width_m" step="0.1"
                min="0.5" value="${START.aisle_width_m}" required></label>
            <label class="field"><span>Margen a las paredes (m)</span><input type="number" name="wall_margin_m" step="0.1"
                min="0" value="${START.wall_margin_m}" required></label>
            <label class="field"><span>Zona de descarga (m)</span><input type="number" name="staging_depth_m" step="0.5"
                min="0" value="${START.staging_depth_m}" required></label>
            <label class="field"><span>Lo que sobra</span><select name="floor_zones">
                <option value="no">Queda libre</option><option value="yes">Zonas de piso</option></select></label>
            <button type="submit" class="btn btn-primary" data-btn-icon="plus">Generar propuesta</button>
        </form>`;
}

/** Proposes the measures of the kind chosen, as adding an element does. */
export function bindGeneratorKind(form, types) {
    form.elements.type.addEventListener('change', () => {
        const kind = types.find((one) => one.code === form.elements.type.value);
        form.elements.element_width_m.value = kind.default_size.width_m;
        form.elements.element_depth_m.value = kind.default_size.length_m;
        form.elements.levels.value = kind.default_levels;
        form.elements.levels.disabled = !kind.has_levels;
        form.elements.level_height_m.value = kind.default_level_height_m;
    });
}

/** What the service receives from the form. */
export function draftFrom(form, types) {
    const kind = types.find((one) => one.code === form.elements.type.value);
    return {
        element_type_id: kind.element_type_id,
        element_width_m: numberOf(form, 'element_width_m', kind.default_size.width_m),
        element_depth_m: numberOf(form, 'element_depth_m', kind.default_size.length_m),
        levels: kind.has_levels ? Math.min(Math.max(numberOf(form, 'levels', 1), 1), 12) : 1,
        level_height_m: numberOf(form, 'level_height_m', kind.default_level_height_m),
        capacity_pallets: numberOf(form, 'capacity_pallets', null),
        capacity_weight_kg: numberOf(form, 'capacity_weight_kg', null),
        aisle_width_m: numberOf(form, 'aisle_width_m', START.aisle_width_m),
        wall_margin_m: numberOf(form, 'wall_margin_m', START.wall_margin_m),
        staging_depth_m: numberOf(form, 'staging_depth_m', START.staging_depth_m),
        floor_zones: form.elements.floor_zones.value === 'yes'
    };
}
