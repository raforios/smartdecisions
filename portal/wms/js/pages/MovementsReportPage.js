/**
 * Reporte de ingresos y salidas: the receipts and orders between two dates,
 * by VENDER's date, to compare with VENDER. By document, each line with what
 * VENDER sent and what the warehouse placed or took out; by product, the
 * totals; and the inconsistencies that arrived those days. Each view is
 * downloaded in Excel as it shows.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { listFacilities, listWarehouses } from '../store.js';
import { escapeHtml, selection, stamp } from '../ui.js';
import { downloadSheet } from '../xlsx.js';
import { COLORS, bars, chartBox, empty } from '../charts.js';

const KINDS = { RECEIPT: 'Ingreso', ORDER: 'Salida' };
const STATUSES = {
    RECEIPT: { RECEIVED: 'Espera el almacén', IN_PROGRESS: 'Espera espacio', COMPLETED: 'Ubicado' },
    ORDER: { RECEIVED: 'Espera el almacén', IN_PROGRESS: 'Espera ingreso', COMPLETED: 'Ejecutado', SHORT: 'Con faltante' }
};
const REASONS = {
    RESENT_WITH_DIFFERENCES: 'Reenvío con otras cantidades de una salida ya ejecutada',
    STOCK_ALREADY_TAKEN: 'Reenvío que baja un ingreso por debajo de lo que queda',
    REPLACEMENT_REFUSED: 'Reenvío de un ingreso con otras cantidades que el almacén rechazó'
};
const VIEWS = {
    documents: {
        label: 'Por documento', file: 'por_documento',
        headers: ['Fecha', 'Tipo', 'Id VENDER', 'N.º WMS', 'Origen', 'Almacén VENDER', 'Proveedor', 'Cliente', 'Estado',
                  'Línea', 'Código', 'Producto', 'Lote', 'Enviado (u.)', 'Hecho (u.)', 'Diferencia (u.)'],
        widths: [11, 9, 14, 9, 14, 14, 26, 26, 18, 7, 16, 30, 14, 13, 13, 14]
    },
    products: {
        label: 'Por producto', file: 'por_producto',
        headers: ['Código', 'Producto', 'Ingresado (u.)', 'Ubicado (u.)', 'Pedido (u.)', 'Retirado (u.)', 'Neto (u.)'],
        widths: [16, 34, 14, 14, 14, 14, 14]
    },
    inconsistencies: {
        label: 'Inconsistencias', file: 'inconsistencias',
        headers: ['Llegó', 'Tipo', 'Id VENDER', 'N.º WMS', 'Motivo', 'Enviado por', 'Código', 'Lote', 'Registrado (u.)',
                  'Reenviado (u.)'],
        widths: [18, 9, 14, 9, 44, 26, 16, 14, 15, 15]
    }
};

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });
const round = (value) => Math.round(value * 1000) / 1000;
const today = () => new Date().toLocaleDateString('en-CA');
const firstOfMonth = () => `${today().slice(0, 8)}01`;
const origin = (document) => (document.initial_load ? 'Carga inicial' : document.direct ? 'Hecho en el WMS' : 'VENDER');
const statusOf = (document) => STATUSES[document.kind][document.status] || document.status;

/** One row per line of each document, as the table and the sheet show it. */
const lineRows = (report) => report.documents.flatMap((document) => document.lines.map((line) => ({ document, line })));

const ROWS = {
    documents: (report) => lineRows(report).map(({ document, line }) => [
        document.document_date, KINDS[document.kind], document.vender_id || '', document.document_id, origin(document),
        document.vender_warehouse_code, document.supplier_name, document.customer_name || '', statusOf(document),
        line.line_number, line.sku, line.name || '', line.lot || '', line.quantity, line.quantity_done,
        round(line.quantity - line.quantity_done)]),
    products: (report) => report.products.map((one) => [
        one.sku, one.name || '', one.received, one.placed, one.ordered, one.taken, round(one.placed - one.taken)]),
    inconsistencies: (report) => report.inconsistencies.flatMap((one) => one.differences.map((difference) => [
        stamp(one.received_at), KINDS[one.kind], one.vender_id || '', one.document_id, REASONS[one.reason] || one.reason,
        one.received_by || '', difference.sku, difference.lot || '', difference.quantity_recorded, difference.quantity_sent]))
};

const EMPTY = {
    documents: 'Ningún ingreso ni salida con fecha de VENDER entre esos días.',
    products: 'Ningún producto se movió entre esos días.',
    inconsistencies: 'Ninguna inconsistencia llegó entre esos días.'
};

// The quantity columns of each view, right-aligned and with thousands; the
// dates, ids, codes and lots stay on one line.
const NUMERIC = { documents: [13, 14, 15], products: [2, 3, 4, 5, 6], inconsistencies: [8, 9] };
const ONE_LINE = { documents: [0, 2, 10, 12], products: [0], inconsistencies: [0, 2, 6, 7] };

// How many products the chart shows: those that moved the most, in and out.
const TOP = 10;

/** The products that moved the most in the report's days: placed against taken out. */
function topChart(canvas, report) {
    const top = [...report.products].sort((one, other) => (other.placed + other.taken) - (one.placed + one.taken))
        .slice(0, TOP);
    if (!top.length) {
        empty(canvas, 'Ningún producto se movió entre esos días.');
        return;
    }
    bars(canvas, {
        labels: top.map((one) => one.sku), lying: true, unit: ' u.',
        series: [{ label: 'Ubicado', data: top.map((one) => one.placed), color: COLORS.teal },
                 { label: 'Retirado', data: top.map((one) => one.taken), color: COLORS.blue }]
    });
}

function tableMarkup(view, rows) {
    if (!rows.length) return `<p class="muted">${EMPTY[view]}</p>`;
    const numeric = new Set(NUMERIC[view]);
    const oneLine = new Set(ONE_LINE[view]);
    const cell = (value, index) => {
        if (!numeric.has(index)) {
            return `<td${oneLine.has(index) ? ' class="nowrap"' : ''}>${escapeHtml(value === '' ? '—' : value)}</td>`;
        }
        const off = view === 'documents' && index === 15 && value !== 0;
        return `<td class="num${off ? ' is-off' : ''}">${number(value)}</td>`;
    };
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr>${VIEWS[view].headers.map((header) => `<th>${header}</th>`).join('')}</tr></thead>
            <tbody>${rows.map((row) => `<tr>${row.map(cell).join('')}</tr>`).join('')}</tbody>
        </table></div>`;
}

export async function mountMovementsReport(host) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => String(one.id) === String(selection.facility)) || facilities[0];
    const warehouses = facility ? await listWarehouses(facility.id) : [];
    let view = 'documents';
    let report = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Reporte de ingresos y salidas</h1>
            <p>Los ingresos y salidas por la fecha del documento de VENDER, para compararlos con VENDER: cada línea con
               lo que envió VENDER y lo que el almacén ubicó o retiró. Las inconsistencias son los reenvíos que el WMS no
               aplicó, por el día en que llegaron.</p>
        </div></header>
        <section class="card">
            <form id="reportForm" class="field-row" novalidate>
                <label class="field"><span>Desde</span><input type="date" name="from" value="${firstOfMonth()}" max="${today()}"></label>
                <label class="field"><span>Hasta</span><input type="date" name="to" value="${today()}" max="${today()}"></label>
                <label class="field"><span>Almacén</span><select name="warehouse">
                    <option value="">Todos</option>${warehouses.map((one) => `<option value="${escapeHtml(one.id)}">${escapeHtml(one.code)}
                        · ${escapeHtml(one.name)}</option>`).join('')}</select></label>
                <label class="field"><span>Producto</span>
                    <input type="search" name="product" placeholder="Código o nombre" maxlength="60"></label>
            </form>
        </section>
        ${chartBox('reportTopChart', `Los ${TOP} productos con más movimiento (u.)`)}
        <section class="card">
            <div class="form-actions">
                ${Object.entries(VIEWS).map(([id, one]) => `<button type="button" class="btn ${id === view ? 'btn-primary' : 'btn-ghost'}"
                    data-view="${id}" aria-pressed="${id === view}">${one.label}</button>`).join('')}
                <button type="button" class="btn btn-secondary" data-btn-icon="download" id="downloadExcel" disabled>Descargar Excel</button>
            </div>
            <div id="reportRows"></div>
        </section>`;

    const form = host.querySelector('#reportForm');
    const target = host.querySelector('#reportRows');
    const download = host.querySelector('#downloadExcel');
    const wanted = () => form.elements.product.value.trim().toLowerCase();
    // The product filter keeps the rows whose code or name has the text.
    const shown = () => {
        const text = wanted();
        const rows = ROWS[view](report);
        if (!text) return rows;
        const at = view === 'documents' ? [10, 11] : view === 'products' ? [0, 1] : [6];
        return rows.filter((row) => at.some((index) => String(row[index]).toLowerCase().includes(text)));
    };
    const paint = () => {
        target.innerHTML = report ? tableMarkup(view, shown()) : '';
        download.disabled = !report;
    };
    const load = async () => {
        report = null;
        target.innerHTML = '<p class="muted">Cargando…</p>';
        download.disabled = true;
        try {
            report = await WmsService.movementsReport(form.elements.from.value, form.elements.to.value,
                form.elements.warehouse.value);
            paint();
            topChart(host.querySelector('#reportTopChart'), report);
        } catch (error) {
            target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudo leer el reporte.'))}</p>`;
        }
    };

    ['from', 'to', 'warehouse'].forEach((name) => form.elements[name].addEventListener('change', load));
    form.elements.product.addEventListener('input', paint);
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
        downloadSheet(`ingresos_salidas_${file}_${report.date_from}_${report.date_to}.xlsx`, {
            name: label, headers, widths, rows: shown()
        });
    });
    await load();
}
