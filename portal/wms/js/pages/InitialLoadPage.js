/**
 * Carga inicial: in a warehouse that already works, VENDER sends what it
 * holds and the walk registers where each product is. Per product and lot:
 * what VENDER sent, what the walk found, what orders took out before it was
 * found, what is still to place (VENDER says it is there and it was not
 * found) and what was found beyond it. The report of differences is printed
 * or downloaded for the client to show VENDER. What the walk registered by
 * mistake is corrected from its row. The walk itself is done here too, as
 * in the app: a row still to place starts it with its product and lot.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { listFacilities, listWarehouses } from '../store.js';
import { escapeHtml, icon, selection } from '../ui.js';
import { downloadSheet } from '../xlsx.js';
import { COLORS, bars, chartBox } from '../charts.js';
import { openTakeBack } from './takeBackDialog.js';
import { attachWalk } from './initialWalk.js';

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });
const HEADERS = ['Código', 'Producto', 'Lote', 'Envió VENDER (u.)', 'Encontrado (u.)', 'Salió antes (u.)',
                 'Por ubicar (u.)', 'De más (u.)'];
const WIDTHS = [16, 34, 14, 17, 15, 15, 15, 12];
const SHOWS = { all: 'Todo', to_place: 'Por ubicar', surplus: 'De más' };

const linesOf = (load, show) => load.lines.filter((one) => show === 'all' || one[show] > 0);
const rowsOf = (load, show) => linesOf(load, show)
    .map((one) => [one.sku, one.name || '', one.lot || '', one.expected, one.found, one.taken_out, one.to_place, one.surplus]);

function figuresMarkup(load) {
    // What is still to place is the rest: a surplus never fills what is missing elsewhere.
    const done = load.expected ? Math.max(0, Math.round(100 * (load.expected - load.to_place) / load.expected)) : 0;
    const stat = (label, value, other) => `<div class="sd-stat"><p class="sd-stat-label">${label}</p>
        <p class="sd-stat-value">${value}</p><p class="sd-stat-other">${other}</p></div>`;
    return `<div class="sd-grid sd-grid-quarters">
        ${stat('Avance', `${done} %`, `${number(load.found)} u. encontradas de ${number(load.expected)}`)}
        ${stat('Por ubicar', number(load.to_place), 'u. que VENDER envió y no se encontraron')}
        ${stat('Salió antes', number(load.taken_out), 'u. que salieron antes de encontrarse')}
        ${stat('De más', number(load.surplus), 'u. encontradas por encima de lo que envió VENDER')}
    </div>`;
}

/** Each product and lot of the load: found, out before being found, still to place and beyond. */
function progressChart(canvas, load) {
    const label = (one) => (one.lot ? `${one.sku} · ${one.lot}` : one.sku);
    bars(canvas, {
        labels: load.lines.map(label), lying: true, stacked: true, unit: ' u.',
        series: [{ label: 'Encontrado', data: load.lines.map((one) => one.found), color: COLORS.teal },
                 { label: 'Salió antes', data: load.lines.map((one) => one.taken_out), color: COLORS.blue },
                 { label: 'Por ubicar', data: load.lines.map((one) => one.to_place), color: COLORS.amber },
                 { label: 'De más', data: load.lines.map((one) => one.surplus), color: COLORS.red }]
    });
}

function tableMarkup(rows, lines) {
    if (!rows.length) return '<p class="muted">Nada que mostrar con ese filtro.</p>';
    // On screen the unit is said once, so the table fits; the sheet keeps it in every header.
    return `<p class="muted small">Cantidades en unidades.</p>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
        <thead><tr>${HEADERS.map((header) => `<th>${header.replace(' (u.)', '')}</th>`).join('')}<th class="no-print"></th></tr></thead>
        <tbody>${rows.map((row, at) => `<tr>${row.map((value, index) => (index > 2
            ? `<td class="num${(index === 6 || index === 7) && value > 0 ? ' is-off' : ''}">${number(value)}</td>`
            : `<td${index !== 1 ? ' class="nowrap"' : ''}>${escapeHtml(value === '' ? '—' : value)}</td>`)).join('')}
            <td class="no-print nowrap">${lines[at].to_place > 0 ? `<button type="button" class="btn-icon" data-place="${at}"
                data-tip="Ubicar" aria-label="Ubicar ${escapeHtml(row[0])}">${icon('stock')}</button>` : ''}${lines[at].found > 0
                ? `<button type="button" class="btn-icon" data-fix="${at}"
                data-tip="Corregir lo registrado" aria-label="Corregir lo registrado de ${escapeHtml(row[0])}">${icon('undo')}</button>` : ''}</td></tr>`).join('')}
        </tbody></table></div>`;
}

export async function mountInitialLoad(host) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => String(one.id) === String(selection.facility)) || facilities[0];
    const warehouses = facility ? await listWarehouses(facility.id) : [];
    const current = warehouses.find((one) => one.id === selection.warehouse) || warehouses[0];
    if (!current) {
        host.innerHTML = '<div class="card"><p>Esta instalación todavía no tiene almacenes.</p></div>';
        return;
    }
    let show = 'all';
    let load = null;
    let walk = null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Carga inicial</h1>
            <p>En un almacén que ya funciona, VENDER envía lo que tiene y el recorrido registra en qué ubicación está cada
               producto. Aquí se ve cuánto falta y las diferencias con VENDER, para imprimirlas o descargarlas y
               mostrárselas a VENDER.</p>
        </div></header>
        <section class="card no-print">
            <div class="field-row">
                <label class="field"><span>Almacén</span><select id="loadWarehouse">${warehouses.map((one) => `
                    <option value="${escapeHtml(one.id)}" ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)}
                    · ${escapeHtml(one.name)}</option>`).join('')}</select></label>
            </div>
        </section>
        <p class="print-only" id="printTitle"></p>
        <div id="loadFigures"></div>
        <section class="card no-print" id="walkCard" hidden>
            <h3>Registrar lo encontrado</h3>
            <p class="muted small">Elige la ubicación en el plano o por su código, busca el producto por su código o parte de su
               nombre, elige el lote y escribe cuántos hay. La ubicación queda elegida para el siguiente producto. El buscador
               del plano muestra dónde ya está un producto.</p>
            <div id="walkHost"></div>
        </section>
        <section class="card">
            <div class="form-actions no-print">
                ${Object.entries(SHOWS).map(([id, label]) => `<button type="button" class="btn ${id === show ? 'btn-primary' : 'btn-ghost'}"
                    data-show="${id}" aria-pressed="${id === show}">${label}</button>`).join('')}
                <button type="button" class="btn btn-secondary" data-btn-icon="download" id="loadExcel" disabled>Descargar Excel</button>
                <button type="button" class="btn btn-secondary" data-btn-icon="print" id="loadPrint" disabled>Imprimir</button>
            </div>
            <div id="loadRows" class="results"><p class="muted">Cargando…</p></div>
        </section>
        <dialog class="home-dialog" id="takeBackDialog"></dialog>`;

    const target = host.querySelector('#loadRows');
    const buttons = [host.querySelector('#loadExcel'), host.querySelector('#loadPrint')];
    const pick = host.querySelector('#loadWarehouse');
    const chosen = () => warehouses.find((one) => String(one.id) === pick.value);
    const paint = () => {
        const lines = linesOf(load, show);
        target.innerHTML = load.lines.length ? tableMarkup(rowsOf(load, show), lines)
            : '<p class="muted">Este almacén no tiene carga inicial: VENDER no envió ningún ingreso marcado como carga inicial.</p>';
        target.querySelectorAll('[data-fix]').forEach((button) => button.addEventListener('click', () => openTakeBack(
            host.querySelector('#takeBackDialog'), pick.value, lines[Number(button.dataset.fix)], async () => {
                await read();
                await walk?.refresh();
            })));
        target.querySelectorAll('[data-place]').forEach((button) => button.addEventListener('click', () =>
            walk?.placeLine(lines[Number(button.dataset.place)])));
    };
    // The walk lives while the warehouse stays chosen; the load it reads is always the last one.
    const openWalk = async () => {
        const card = host.querySelector('#walkCard');
        walk = null;
        card.hidden = !load?.lines.length;
        if (card.hidden) return;
        try {
            walk = await attachWalk(host.querySelector('#walkHost'), { warehouse: chosen(), load: () => load, onFound: read });
        } catch (error) {
            host.querySelector('#walkHost').innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudo abrir el recorrido.'))}</p>`;
        }
    };
    const read = async () => {
        load = null;
        buttons.forEach((button) => { button.disabled = true; });
        host.querySelector('#loadFigures').innerHTML = '';
        target.innerHTML = '<p class="muted">Cargando…</p>';
        try {
            load = await WmsService.initialLoad(pick.value);
        } catch (error) {
            target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudo leer la carga inicial.'))}</p>`;
            return;
        }
        const warehouse = chosen();
        host.querySelector('#printTitle').textContent = `${facility.name} · ${warehouse.code} · ${warehouse.name} — `
            + `carga inicial al ${new Date().toLocaleDateString('es-BO')}`;
        const figures = host.querySelector('#loadFigures');
        figures.innerHTML = figuresMarkup(load) + (load.lines.length ? chartBox('loadChart', 'Avance por producto y lote (u.)') : '');
        if (load.lines.length) progressChart(figures.querySelector('#loadChart'), load);
        buttons.forEach((button) => { button.disabled = !load.lines.length; });
        paint();
    };

    pick.addEventListener('change', async () => {
        selection.warehouse = pick.value;
        await read();
        await openWalk();
    });
    host.querySelectorAll('[data-show]').forEach((button) => button.addEventListener('click', () => {
        show = button.dataset.show;
        host.querySelectorAll('[data-show]').forEach((one) => {
            const on = one === button;
            one.setAttribute('aria-pressed', String(on));
            one.classList.toggle('btn-primary', on);
            one.classList.toggle('btn-ghost', !on);
        });
        paint();
    }));
    buttons[0].addEventListener('click', () => {
        const warehouse = chosen();
        downloadSheet(`carga_inicial_${warehouse.code}_${new Date().toLocaleDateString('en-CA')}.xlsx`, {
            name: 'Carga inicial', headers: HEADERS, widths: WIDTHS, rows: rowsOf(load, show)
        });
    });
    buttons[1].addEventListener('click', () => window.print());
    await read();
    await openWalk();
}
