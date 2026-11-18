/**
 * Existencias: what each location of a warehouse holds, product by product
 * and lot by lot (Rafael, 16-nov-2026), filtered by product, and downloaded
 * in Excel when someone asks for it.
 */
import { WmsService } from '../services/WmsService.js';
import { listFacilities, listWarehouses } from '../store.js';
import { escapeHtml, selection } from '../ui.js';
import { downloadSheet } from '../xlsx.js';

const HEADERS = ['Ubicación', 'Código', 'Producto', 'Lote', 'Vencimiento', 'Cantidad', 'Unidad', 'Ocupación del nivel (%)'];
const WIDTHS = [16, 16, 44, 14, 13, 11, 10, 12];
const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

/** One row per product and lot of each location, by location code. */
function rowsOf(stock) {
    return stock.locations
        .flatMap((location) => location.items.map((item) => ({ code: location.code, used: location.used_volume_pct, ...item })))
        .sort((one, other) => one.code.localeCompare(other.code, 'es', { numeric: true }) || one.sku.localeCompare(other.sku));
}

function tableMarkup(rows) {
    if (!rows.length) return '<p class="muted">Nada que mostrar: el almacén está vacío o ningún producto coincide.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr>${HEADERS.map((header) => `<th>${header}</th>`).join('')}</tr></thead>
            <tbody>${rows.map((row) => `
                <tr><td><span class="code">${escapeHtml(row.code)}</span></td><td><span class="code">${escapeHtml(row.sku)}</span></td>
                    <td>${escapeHtml(row.description)}</td><td class="stock-lot">${escapeHtml(row.lot || '—')}</td><td>${escapeHtml(row.expiry_date || '—')}</td>
                    <td>${number(row.quantity)}</td><td>${escapeHtml(row.base_unit)}</td><td>${Math.round(row.used)} %</td></tr>`).join('')}
            </tbody></table></div>`;
}

export async function mountStockReport(host, { go, view }) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => String(one.id) === String(selection.facility)) || facilities[0];
    if (!facility) {
        host.innerHTML = '<div class="card"><p>Primero crea una instalación.</p></div>';
        return;
    }
    selection.facility = facility.id;
    const warehouses = await listWarehouses(facility.id);
    const current = warehouses.find((one) => String(one.id) === String(selection.warehouse)) || warehouses[0];
    if (!current) {
        host.innerHTML = '<div class="card"><p>Esta instalación todavía no tiene almacenes.</p></div>';
        return;
    }
    selection.warehouse = current.id;
    const all = rowsOf(await WmsService.warehouseStock(current.id));

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Existencias · ${escapeHtml(current.code)} ${escapeHtml(current.name)}</h1>
            <p>Lo que guarda cada ubicación, producto por producto y lote por lote.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}</select></label>
        </header>
        <section class="card">
            <div class="field-row">
                <label class="field"><span>Producto</span>
                    <input type="search" id="productFilter" placeholder="Código o nombre" maxlength="60"></label>
            </div>
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" data-btn-icon="download" id="downloadExcel">Descargar Excel</button>
            </div>
            <div id="stockRows">${tableMarkup(all)}</div>
        </section>`;

    const filter = host.querySelector('#productFilter');
    const shown = () => {
        const wanted = filter.value.trim().toLowerCase();
        return wanted ? all.filter((row) => `${row.sku} ${row.description}`.toLowerCase().includes(wanted)) : all;
    };
    filter.addEventListener('input', () => {
        host.querySelector('#stockRows').innerHTML = tableMarkup(shown());
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        mountStockReport(host, { go, view });
    });
    host.querySelector('#downloadExcel').addEventListener('click', () => {
        const day = new Date().toISOString().slice(0, 10);
        downloadSheet(`existencias_${current.code}_${day}.xlsx`, {
            name: 'Existencias', headers: HEADERS, widths: WIDTHS,
            rows: shown().map((row) => [row.code, row.sku, row.description, row.lot, row.expiry_date,
                                        row.quantity, row.base_unit, Math.round(row.used)])
        });
    });
}
