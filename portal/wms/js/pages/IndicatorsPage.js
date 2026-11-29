/**
 * Indicadores: how the warehouse works between two dates. Each receipt from
 * VENDER is a truck that unloads and each order a truck that loads: how
 * many, how much, how long they took and how much of the orders went out.
 * How full each warehouse and aisle is and what expires are as of now. The
 * inconsistencies and each operator's movements complete it. Each table is
 * downloaded in Excel as it shows.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { listFacilities, listWarehouses } from '../store.js';
import { escapeHtml, selection } from '../ui.js';
import { downloadSheet } from '../xlsx.js';
import { drawIndicatorCharts, indicatorChartsMarkup } from './indicatorCharts.js';

const REASONS = {
    RESENT_WITH_DIFFERENCES: 'Reenvío con otras cantidades de una salida ya ejecutada',
    STOCK_ALREADY_TAKEN: 'Reenvío que baja un ingreso por debajo de lo que queda',
    REPLACEMENT_REFUSED: 'Reenvío de un ingreso con otras cantidades que el almacén rechazó'
};
const STATUSES = { BUILDING: 'En construcción', IN_USE: 'En uso' };

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });
const today = () => new Date().toLocaleDateString('en-CA');
const firstOfMonth = () => `${today().slice(0, 8)}01`;
const hours = (value) => (value === null ? '—' : `${number(value)} h`);

/** Each table: its title, its file, its columns (with the numeric ones) and its rows. */
const VIEWS = {
    trucks: {
        label: 'Camiones por día', file: 'camiones', numeric: [1, 2, 3, 4],
        headers: ['Fecha', 'Descargan (ingresos)', 'Unidades que entran', 'Cargan (salidas)', 'Unidades pedidas'],
        widths: [12, 20, 20, 18, 18],
        empty: 'Ningún ingreso ni salida con fecha de VENDER entre esos días.',
        rows: (found) => {
            const days = new Map();
            const add = (list, at) => list.forEach((one) => {
                const row = days.get(one.day) || [one.day, 0, 0, 0, 0];
                row[at] = one.documents;
                row[at + 1] = one.units;
                days.set(one.day, row);
            });
            add(found.receipts.by_day, 1);
            add(found.orders.by_day, 3);
            return [...days.values()].sort((one, other) => one[0].localeCompare(other[0]));
        }
    },
    occupancy: {
        label: 'Ocupación', file: 'ocupacion', numeric: [3, 4, 5],
        headers: ['Almacén', 'Estado', 'Pasillo', 'Ubicaciones', 'Con productos', 'Ocupación por volumen (%)'],
        widths: [24, 16, 10, 13, 15, 24],
        empty: 'No hay almacenes que mostrar.',
        rows: (found) => found.occupancy.flatMap((one) => [
            [`${one.code} · ${one.name}`, STATUSES[one.status] || one.status, 'Todos', one.locations, one.occupied,
             one.used_volume_pct],
            ...one.aisles.map((aisle) => [`${one.code} · ${one.name}`, STATUSES[one.status] || one.status,
                                          aisle.aisle_number, aisle.locations, aisle.occupied, aisle.used_volume_pct])])
    },
    expiry: {
        label: 'Vencimientos', file: 'vencimientos', numeric: [6, 7],
        headers: ['Estado', 'Almacén', 'Código', 'Producto', 'Lote', 'Vence', 'Días', 'Cantidad (u.)'],
        widths: [12, 10, 16, 30, 14, 12, 8, 14],
        empty: 'Ningún lote guardado venció ni vence en los próximos días.',
        rows: (found) => [...found.expired.map((one) => ['Vencido', one]), ...found.expiring.map((one) => ['Por vencer', one])]
            .map(([state, one]) => [state, one.warehouse_code, one.sku, one.name || '', one.lot, one.expiry_date,
                                    one.days_left, one.quantity])
    },
    inconsistencies: {
        label: 'Inconsistencias', file: 'inconsistencias', numeric: [1],
        headers: ['Motivo', 'Cantidad'], widths: [60, 12],
        empty: 'Ninguna inconsistencia llegó entre esos días.',
        rows: (found) => found.inconsistencies.map((one) => [REASONS[one.reason] || one.reason, one.count])
    },
    operators: {
        label: 'Almaceneros', file: 'almaceneros', numeric: [1, 2, 3],
        headers: ['Usuario', 'Movimientos', 'Días con movimientos', 'Por día'], widths: [32, 14, 20, 10],
        empty: 'Nadie ubicó, retiró ni movió productos entre esos días.',
        rows: (found) => found.operators.map((one) => [one.user || '—', one.movements, one.days, one.per_day])
    }
};

function tableMarkup(view, rows) {
    if (!rows.length) return `<p class="muted">${VIEWS[view].empty}</p>`;
    const numeric = new Set(VIEWS[view].numeric);
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr>${VIEWS[view].headers.map((header) => `<th>${header}</th>`).join('')}</tr></thead>
            <tbody>${rows.map((row) => `<tr>${row.map((value, index) => (numeric.has(index)
                ? `<td class="num">${number(value)}</td>`
                : `<td${index === 0 ? ' class="nowrap"' : ''}>${escapeHtml(value === '' ? '—' : value)}</td>`)).join('')}</tr>`).join('')}
            </tbody></table></div>`;
}

/** The figures over the tables: the trucks, how much went out, how long, how full and what expires. */
function figuresMarkup(found) {
    const { receipts, orders } = found;
    const locations = found.occupancy.reduce((sum, one) => sum + one.locations, 0);
    const used = locations ? found.occupancy.reduce((sum, one) => sum + one.used_volume_pct * one.locations, 0) / locations : 0;
    const stat = (label, value, other) => `<div class="sd-stat"><p class="sd-stat-label">${label}</p>
        <p class="sd-stat-value">${value}</p><p class="sd-stat-other">${other}</p></div>`;
    return `
        <div class="sd-grid sd-grid-quarters">
            ${stat('Camiones que descargan', number(receipts.documents), `${number(receipts.units)} u. · ${receipts.waiting} esperan lugar`)}
            ${stat('Camiones que cargan', number(orders.documents), `${number(orders.units)} u. pedidas`)}
            ${stat('Cumplimiento de salidas', orders.fill_rate_pct === null ? '—' : `${number(orders.fill_rate_pct)} %`,
                   `${number(orders.taken)} u. retiradas · ${orders.short} con faltante`)}
            ${stat('Ocupación por volumen', `${Math.round(used)} %`, `${locations} ubicaciones, promedio`)}
        </div>
        <div class="sd-grid sd-grid-quarters">
            ${stat('Tiempo de ingreso', hours(receipts.average_hours), 'de la llegada a ubicado entero')}
            ${stat('Tiempo de salida', hours(orders.average_hours), 'de la llegada a retirado entero')}
            ${stat('Lotes vencidos', found.expired.length, 'guardados todavía')}
            ${stat('Por vencer', found.expiring.length, `en los próximos ${found.expiry_warning_days} días`)}
        </div>`;
}

export async function mountIndicators(host) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => String(one.id) === String(selection.facility)) || facilities[0];
    const warehouses = facility ? await listWarehouses(facility.id) : [];
    let view = 'trucks';
    let found = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Indicadores</h1>
            <p>Cómo trabaja el almacén entre dos fechas. Cada ingreso de VENDER es un camión que descarga y cada salida
               uno que carga, por la fecha del documento de VENDER. La ocupación y los vencimientos son los de hoy.</p>
        </div></header>
        <section class="card">
            <form id="indicatorsForm" class="field-row" novalidate>
                <label class="field"><span>Desde</span><input type="date" name="from" value="${firstOfMonth()}" max="${today()}"></label>
                <label class="field"><span>Hasta</span><input type="date" name="to" value="${today()}" max="${today()}"></label>
                <label class="field"><span>Almacén</span><select name="warehouse">
                    <option value="">Todos</option>${warehouses.map((one) => `<option value="${escapeHtml(one.id)}">${escapeHtml(one.code)}
                        · ${escapeHtml(one.name)}</option>`).join('')}</select></label>
            </form>
        </section>
        <div id="indicatorFigures"></div>
        <section class="card">
            <div class="form-actions">
                ${Object.entries(VIEWS).map(([id, one]) => `<button type="button" class="btn ${id === view ? 'btn-primary' : 'btn-ghost'}"
                    data-view="${id}" aria-pressed="${id === view}">${one.label}</button>`).join('')}
                <button type="button" class="btn btn-secondary" data-btn-icon="download" id="downloadExcel" disabled>Descargar Excel</button>
            </div>
            <div id="indicatorRows" class="results"></div>
        </section>`;

    const form = host.querySelector('#indicatorsForm');
    const figures = host.querySelector('#indicatorFigures');
    const target = host.querySelector('#indicatorRows');
    const download = host.querySelector('#downloadExcel');
    const paint = () => {
        target.innerHTML = found ? tableMarkup(view, VIEWS[view].rows(found)) : '';
        download.disabled = !found;
    };
    const load = async () => {
        found = null;
        figures.innerHTML = '';
        target.innerHTML = '<p class="muted">Cargando…</p>';
        download.disabled = true;
        try {
            found = await WmsService.indicators(form.elements.from.value, form.elements.to.value,
                form.elements.warehouse.value);
            figures.innerHTML = figuresMarkup(found) + indicatorChartsMarkup();
            drawIndicatorCharts(figures, found, REASONS);
            paint();
        } catch (error) {
            target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudieron leer los indicadores.'))}</p>`;
        }
    };

    ['from', 'to', 'warehouse'].forEach((name) => form.elements[name].addEventListener('change', load));
    form.addEventListener('submit', (event) => event.preventDefault());
    host.querySelectorAll('[data-view]').forEach((button) => button.addEventListener('click', () => {
        view = button.dataset.view;
        host.querySelectorAll('[data-view]').forEach((one) => {
            const on = one === button;
            one.setAttribute('aria-pressed', String(on));
            one.classList.toggle('btn-primary', on);
            one.classList.toggle('btn-ghost', !on);
        });
        paint();
    }));
    download.addEventListener('click', () => {
        const { label, file, headers, widths } = VIEWS[view];
        downloadSheet(`indicadores_${file}_${found.date_from}_${found.date_to}.xlsx`, {
            name: label, headers, widths, rows: VIEWS[view].rows(found)
        });
    });
    await load();
}
