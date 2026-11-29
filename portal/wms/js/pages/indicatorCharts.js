/**
 * The charts of the indicators: how full the warehouses are, the trucks of
 * each day, the fill rate of each day, what expires week by week, the
 * inconsistencies by reason and each operator's movements.
 */
import { COLORS, bars, chartBox, empty, gauge, percentLine } from '../charts.js';

/** The boxes, before they are drawn. */
export const indicatorChartsMarkup = () => `
    <div class="sd-grid sd-grid-half">
        ${chartBox('indFullChart', 'Ocupación de los almacenes')}
        ${chartBox('indTrucksChart', 'Camiones por día')}
        ${chartBox('indFillChart', 'Cumplimiento de salidas por día')}
        ${chartBox('indExpiryChart', 'Vencimientos por semana (u.)')}
        ${chartBox('indReasonsChart', 'Inconsistencias por motivo')}
        ${chartBox('indOperatorsChart', 'Movimientos por almacenero')}
    </div>`;

const dayLabel = (iso) => `${Number(iso.slice(8, 10))}/${Number(iso.slice(5, 7))}`;

/** The Monday of a date's week, as a date of the calendar. */
function weekOf(iso) {
    const day = new Date(`${iso}T12:00:00`);
    day.setDate(day.getDate() - ((day.getDay() + 6) % 7));
    return day.toLocaleDateString('en-CA');
}

/**
 * Draws the indicators' charts.
 *
 * @param {HTMLElement} host - Where the boxes are.
 * @param {object} found - What the service answered.
 * @param {object} reasons - The text of each inconsistency's reason.
 */
export function drawIndicatorCharts(host, found, reasons) {
    const locations = found.occupancy.reduce((sum, one) => sum + one.locations, 0);
    gauge(host.querySelector('#indFullChart'), locations
        ? found.occupancy.reduce((sum, one) => sum + one.used_volume_pct * one.locations, 0) / locations : 0);

    const days = [...new Set([...found.receipts.by_day, ...found.orders.by_day].map((one) => one.day))].sort();
    const countOn = (list) => days.map((day) => list.find((one) => one.day === day)?.documents || 0);
    if (!days.length) {
        empty(host.querySelector('#indTrucksChart'), 'Ningún ingreso ni salida con fecha de VENDER en estas fechas.');
    } else bars(host.querySelector('#indTrucksChart'), {
        labels: days.map(dayLabel), unit: ' camiones',
        series: [{ label: 'Descargan (ingresos)', data: countOn(found.receipts.by_day), color: COLORS.teal },
                 { label: 'Cargan (salidas)', data: countOn(found.orders.by_day), color: COLORS.blue }]
    });

    const orderDays = found.orders.by_day.filter((one) => one.units > 0 && one.done !== undefined);
    if (orderDays.length) {
        percentLine(host.querySelector('#indFillChart'), {
            labels: orderDays.map((one) => dayLabel(one.day)), label: 'Cumplimiento', color: COLORS.teal,
            data: orderDays.map((one) => Math.round(1000 * one.done / one.units) / 10)
        });
    } else {
        empty(host.querySelector('#indFillChart'), 'No hay salidas con lo retirado por día en estas fechas.');
    }

    const weeks = new Map();
    const expired = found.expired.reduce((sum, one) => sum + one.quantity, 0);
    found.expiring.forEach((one) => {
        const week = weekOf(one.expiry_date);
        weeks.set(week, (weeks.get(week) || 0) + one.quantity);
    });
    const ordered = [...weeks.keys()].sort();
    if (!expired && !ordered.length) {
        empty(host.querySelector('#indExpiryChart'),
              `Ningún lote guardado venció ni vence en los próximos ${found.expiry_warning_days} días.`);
    } else bars(host.querySelector('#indExpiryChart'), {
        labels: [...(expired ? ['Vencido'] : []), ...ordered.map((week) => `Semana del ${dayLabel(week)}`)],
        unit: ' u.',
        series: [{ label: 'Unidades', data: [...(expired ? [expired] : []), ...ordered.map((week) => weeks.get(week))],
                   color: [...(expired ? [COLORS.red] : []), ...ordered.map(() => COLORS.amber)] }]
    });

    if (!found.inconsistencies.length) {
        empty(host.querySelector('#indReasonsChart'), 'Ninguna inconsistencia llegó en estas fechas.');
    } else bars(host.querySelector('#indReasonsChart'), {
        labels: found.inconsistencies.map((one) => reasons[one.reason] || one.reason), lying: true,
        series: [{ label: 'Inconsistencias', data: found.inconsistencies.map((one) => one.count), color: COLORS.amber }]
    });

    if (!found.operators.length) {
        empty(host.querySelector('#indOperatorsChart'), 'Nadie ubicó, retiró ni movió productos en estas fechas.');
    } else bars(host.querySelector('#indOperatorsChart'), {
        labels: found.operators.map((one) => one.user || '—'), lying: true, unit: ' movimientos',
        series: [{ label: 'Movimientos', data: found.operators.map((one) => one.movements), color: COLORS.blue }]
    });
}
