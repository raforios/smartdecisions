/**
 * The charts of the home page, for the warehouse chosen: how full it is,
 * what came in and went out over the last two weeks, how full each aisle
 * is, and how many products stand below, near or above their range.
 */
import { COLORS, bars, chartBox, empty, gauge } from '../charts.js';

const DAYS = 14;
const LEVELS = [
    ['BELOW_MIN', 'Bajo el mínimo', () => COLORS.red],
    ['NEAR_MIN', 'Cerca del mínimo', () => COLORS.amber],
    ['NORMAL', 'En rango', () => COLORS.teal],
    ['ABOVE_MAX', 'Sobre el máximo', () => COLORS.blue],
    [null, 'Sin rango', () => COLORS.grey]
];

/** The boxes, before they are drawn. */
export const homeChartsMarkup = () => `
    <div class="sd-grid sd-grid-half">
        ${chartBox('homeFullChart', 'Ocupación del almacén')}
        ${chartBox('homeDaysChart', `Ingresos y salidas, últimos ${DAYS} días (u.)`)}
        ${chartBox('homeAislesChart', 'Ocupación por pasillo (%)')}
        ${chartBox('homeLevelsChart', 'Productos según su stock')}
    </div>`;

/** The last days, oldest first, as the service's zone writes them. */
function lastDays() {
    const today = new Date();
    return Array.from({ length: DAYS }, (_, index) => {
        const day = new Date(today);
        day.setDate(today.getDate() - (DAYS - 1 - index));
        return day.toLocaleDateString('en-CA');
    });
}

const dayLabel = (iso) => `${Number(iso.slice(8, 10))}/${Number(iso.slice(5, 7))}`;

/**
 * Draws the home page's charts.
 *
 * @param {HTMLElement} host - Where the boxes are.
 * @param {object} data
 * @param {number} data.fullness - How full the warehouse is, in percent.
 * @param {object[]} data.movements - Its kardex.
 * @param {object} data.layout - Its aisles and elements.
 * @param {Map<string, object>} data.byLabel - What each location holds, by label.
 * @param {object[]} data.levels - Each product's level against its range.
 */
export function drawHomeCharts(host, { fullness, movements, layout, byLabel, levels }) {
    gauge(host.querySelector('#homeFullChart'), fullness);

    const days = lastDays();
    const sum = (kinds) => days.map((day) => movements
        .filter((one) => kinds.includes(one.kind) && new Date(one.created_at).toLocaleDateString('en-CA') === day)
        .reduce((total, one) => total + one.quantity, 0));
    bars(host.querySelector('#homeDaysChart'), {
        labels: days.map(dayLabel), unit: ' u.',
        series: [{ label: 'Ingresó', data: sum(['PUTAWAY', 'FOUND']), color: COLORS.teal },
                 { label: 'Salió', data: sum(['PICK']), color: COLORS.blue }]
    });

    const aisles = [...layout.aisles].sort((one, other) => one.number - other.number);
    const usedOf = (aisle) => {
        const spots = layout.elements.filter((one) => one.aisle_id === aisle.id).flatMap((one) => one.locations);
        return spots.length
            ? Math.round(spots.reduce((total, spot) => total + (byLabel.get(spot.label_id)?.used_volume_pct || 0), 0)
                         / spots.length * 10) / 10
            : 0;
    };
    if (!aisles.length) {
        empty(host.querySelector('#homeAislesChart'), 'Este almacén todavía no tiene pasillos.');
    } else bars(host.querySelector('#homeAislesChart'), {
        labels: aisles.map((one) => one.name || `Pasillo ${one.number}`), lying: true, unit: ' %', max: 100,
        series: [{ label: 'Ocupación', data: aisles.map(usedOf), color: COLORS.teal }]
    });

    const counts = LEVELS.map(([level]) => levels.filter((one) => (one.level ?? null) === level).length);
    if (!levels.length) {
        empty(host.querySelector('#homeLevelsChart'), 'Este almacén no guarda productos con rango de stock.');
    } else bars(host.querySelector('#homeLevelsChart'), {
        labels: LEVELS.map(([, label]) => label), unit: ' productos',
        series: [{ label: 'Productos', data: counts, color: LEVELS.map(([, , color]) => color()) }]
    });
}
