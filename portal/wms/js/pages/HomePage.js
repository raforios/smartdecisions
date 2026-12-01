/**
 * Inicio: where the WMS opens. The facilities with
 * their warehouses and status; choosing a warehouse shows its plan (each
 * element as full as it is), its last receipt placed, its last pick and what
 * it holds, product by product, with its locations. The plan shows how full
 * each element is or how near what it holds is to expiring, and a product
 * searched for lights up the elements that hold it. Choosing an element of
 * the plan opens what each of its levels holds and how much room is left.
 *From here the user goes on to receive, dispatch or
 * move. Everything is read from what the service already answers.
 */
import { WmsService } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, icon, selection, stamp } from '../ui.js';
import { occupancyOf, occupancyTitle, PlanEditor } from '../plan.js';
import { attachPlan3D } from '../planSwitch.js';
import { aislePart, planLabel } from '../codes.js';
import { alarmMarkup, levelBadge, levelsBySku } from '../levels.js';
import { LIGHT_FILL, attachPlanFinder, expiryOf, holdsProduct } from '../planFinder.js';
import { drawHomeCharts, homeChartsMarkup } from './homeCharts.js';

const statusBadge = (inUse) => (inUse
    ? '<span class="badge badge-info">en uso</span>'
    : '<span class="badge badge-warn">en construcción</span>');
const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

function facilitiesMarkup(facilities, warehousesOf, current) {
    return `<div class="sd-grid sd-grid-half">${facilities.map((facility, index) => {
        const warehouses = warehousesOf[index];
        return `
            <section class="sd-panel">
                <div class="sd-panel-head"><h2>${escapeHtml(facility.code)} · ${escapeHtml(facility.name)}</h2>
                    ${statusBadge(warehouses.some((one) => one.in_use))}</div>
                <p class="muted small">${escapeHtml(facility.city)}${facility.address ? ` · ${escapeHtml(facility.address)}` : ''}</p>
                ${warehouses.length ? `<div class="home-warehouses">${warehouses.map((one) => `
                    <button type="button" class="home-warehouse${current && one.id === current.id ? ' is-active' : ''}"
                            data-facility="${escapeHtml(facility.id)}" data-warehouse="${escapeHtml(one.id)}">
                        <strong>${escapeHtml(one.code)}</strong> ${escapeHtml(one.name)} ${statusBadge(one.in_use)}
                    </button>`).join('')}</div>` : '<p class="sd-empty">Todavía no tiene almacenes.</p>'}
            </section>`;
    }).join('')}</div>`;
}

/** What the warehouse holds, product by product, in base units. */
function holdingsOf(stock) {
    const products = new Map();
    stock.locations.forEach((location) => location.items.forEach((item) => {
        const one = products.get(item.sku) || { ...item, quantity: 0, locations: new Set(), lots: new Set() };
        one.quantity += item.quantity;
        one.locations.add(location.code);
        if (item.lot) one.lots.add(item.lot);
        products.set(item.sku, one);
    }));
    return [...products.values()].sort((one, other) => one.sku.localeCompare(other.sku));
}

function movementMarkup(title, movement) {
    if (!movement) return `<section class="sd-panel"><div class="sd-panel-head"><h2>${title}</h2></div><p class="sd-empty">Todavía no hay.</p></section>`;
    return `
        <section class="sd-panel"><div class="sd-panel-head"><h2>${title}</h2><span class="muted small">${stamp(movement.created_at)}</span></div>
            <p>${productMarkup(movement)}${movement.lot ? ` · lote ${escapeHtml(movement.lot)}` : ''}</p>
            <p><strong>${number(movement.quantity)}</strong> u.
               ${movement.to_code ? `en <span class="code">${escapeHtml(movement.to_code)}</span>` : ''}
               ${movement.from_code ? `desde <span class="code">${escapeHtml(movement.from_code)}</span>` : ''}</p>
            <p class="muted small">${escapeHtml(movement.created_by)}</p>
        </section>`;
}

/** What each level of an element holds and how much room it has left. */
function elementMarkup(element, typeName, byLabel) {
    return `
        <div class="sd-panel-head"><h2>${escapeHtml(typeName)} <span class="code">${escapeHtml(element.code)}</span></h2>
            <button type="button" class="btn-icon" data-close aria-label="Cerrar">${icon('close')}</button></div>
        ${element.locations.map((spot) => {
            const held = byLabel.get(spot.label_id);
            const used = held ? held.used_volume_pct : 0;
            return `<section class="home-level">
                <p class="panel-label"><span class="code">${escapeHtml(spot.code)}</span>
                    · ${Math.round(used)} % ocupado · ${Math.max(0, Math.round(100 - used))} % libre</p>
                ${held && held.items.length ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
                    <thead><tr><th>Producto</th><th>Proveedor</th><th>Lote</th><th>Vencimiento</th><th>Cantidad</th></tr></thead>
                    <tbody>${held.items.map((one) => `<tr><td>${productMarkup(one)}</td>
                        <td>${escapeHtml(one.supplier)}</td><td>${escapeHtml(one.lot || '—')}</td>
                        <td>${escapeHtml(one.expiry_date || '—')}</td>
                        <td>${number(one.quantity)} u.</td></tr>`).join('')}</tbody>
                    </table></div>` : '<p class="muted small">Vacío.</p>'}
            </section>`;
        }).join('')}`;
}

const LIGHT_WORDS = { GREEN: 'verde', YELLOW: 'amarillo', RED: 'rojo' };

/** The tooltip of an element on the expiry plan: each level, its first expiry and its light. */
function expiryTitle(element, byLabel) {
    return element.locations.map((spot) => {
        const held = byLabel.get(spot.label_id);
        const dates = (held?.items || []).map((one) => one.expiry_date).filter(Boolean).sort();
        return `${spot.code}: ${dates.length ? `vence ${dates[0]} (${LIGHT_WORDS[held.expiry_light]})`
            : held?.items.length ? 'sin vencimiento' : 'vacío'}`;
    }).join('\n');
}

function holdingsMarkup(holdings, levels) {
    if (!holdings.length) return '<p class="sd-empty">El almacén está vacío.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Producto</th><th>Proveedor</th><th>Existencia</th><th>Nivel</th><th>Lotes</th><th>Ubicaciones</th></tr></thead>
            <tbody>${holdings.map((one) => `
                <tr><td>${productMarkup(one)}</td><td>${escapeHtml(one.supplier)}</td>
                    <td>${number(one.quantity)} u.</td><td>${levelBadge(levels.get(one.sku))}</td><td>${one.lots.size || '—'}</td>
                    <td>${[...one.locations].sort((a, b) => a.localeCompare(b, 'es', { numeric: true }))
                        .map((code) => `<span class="code">${escapeHtml(code)}</span>`).join(' ')}</td></tr>`).join('')}
            </tbody></table></div>`;
}

export async function mountHome(host, { go, view }) {
    const facilities = await listFacilities();
    if (!facilities.length) {
        host.innerHTML = `<header class="sd-page-head"><div><h1>Inicio</h1></div></header>
            <div class="card"><p>Todavía no hay instalaciones. Empieza en Layout › Instalaciones.</p></div>`;
        return;
    }
    const warehousesOf = await Promise.all(facilities.map((one) => listWarehouses(one.id)));
    const all = warehousesOf.flat();
    const current = all.find((one) => String(one.id) === String(selection.warehouse)) || all[0];

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Inicio</h1>
            <p>Tus instalaciones y sus almacenes. Elige un almacén para ver su plano, su último ingreso, su última salida
               y lo que guarda; desde ahí sigues con los ingresos y las salidas.</p>
        </div></header>
        ${facilitiesMarkup(facilities, warehousesOf, current)}
        <div id="homeWarehouse"></div>`;
    host.querySelectorAll('.home-warehouse').forEach((button) => button.addEventListener('click', () => {
        selection.facility = button.dataset.facility;
        selection.warehouse = button.dataset.warehouse;
        mountHome(host, { go, view });
    }));
    if (!current) return;
    const facility = facilities[warehousesOf.findIndex((list) => list.includes(current))];
    selection.facility = facility.id;
    selection.warehouse = current.id;

    const [types, layout, stock, kardex, stockLevels] = await Promise.all([
        elementTypes(), warehouseLayout(current), WmsService.warehouseStock(current.id),
        WmsService.movements(current.id), WmsService.stockLevels(current.id)]);
    const warehouse = layout.warehouse;
    const byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
    const levels = layout.elements.flatMap((one) => one.locations);
    const fullness = levels.length
        ? levels.reduce((sum, spot) => sum + (byLabel.get(spot.label_id)?.used_volume_pct || 0), 0) / levels.length : 0;
    const holdings = holdingsOf(stock);
    const lastIn = kardex.items.find((one) => one.kind === 'PUTAWAY');
    const lastOut = kardex.items.find((one) => one.kind === 'PICK');

    host.querySelector('#homeWarehouse').innerHTML = `
        <div class="sd-page-head"><div><h2>${escapeHtml(current.code)} · ${escapeHtml(current.name)} ${statusBadge(current.in_use)}</h2>
            <p class="muted">${escapeHtml(facility.name)} · ${escapeHtml(facility.city)}</p></div>
            <div class="form-actions">
                <button type="button" class="btn btn-primary" data-btn-icon="download" id="goInbound">Ingresos</button>
                <button type="button" class="btn btn-primary" data-btn-icon="upload" id="goOutbound">Salidas</button>
                <button type="button" class="btn btn-primary" data-btn-icon="refresh" id="goMovements">Movimientos</button>
                <button type="button" class="btn btn-secondary" data-btn-icon="pulse" id="goIndicators">Indicadores</button>
            </div></div>
        <div class="sd-grid sd-grid-quarters">
            <div class="sd-stat"><p class="sd-stat-label">Ubicaciones</p><p class="sd-stat-value">${levels.length}</p>
                <p class="sd-stat-other">${stock.locations.length} con productos</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Ocupación por volumen</p><p class="sd-stat-value">${Math.round(fullness)} %</p>
                <p class="sd-stat-other">promedio de sus ubicaciones</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Productos</p><p class="sd-stat-value">${holdings.length}</p>
                <p class="sd-stat-other">distintos guardados</p></div>
            <div class="sd-stat"><p class="sd-stat-label">Movimientos</p><p class="sd-stat-value">${kardex.items.length}</p>
                <p class="sd-stat-other">en su kárdex</p></div>
        </div>
        ${homeChartsMarkup()}
        <div class="sd-grid sd-grid-wide">
            <section class="card plan-card"><div id="homeFinder"></div><div class="plan-host" id="homePlan"></div></section>
            <div class="sd-grid">${movementMarkup('Último ingreso', lastIn)}${movementMarkup('Última salida', lastOut)}</div>
        </div>
        ${alarmMarkup(stockLevels)}
        <section class="card"><h3>Existencias</h3>${holdingsMarkup(holdings, levelsBySku(stockLevels))}</section>
        <dialog class="home-dialog" id="levelDialog"></dialog>`;

    drawHomeCharts(host, { fullness, movements: kardex.items, layout, byLabel, levels: stockLevels.items });
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const shown = attachPlanFinder(host.querySelector('#homeFinder'), {
        stock, onChange: () => editor.render(), onRanges: () => mountHome(host, { go, view }) });
    const elementLook = (item) => {
        const base = { kind: 'element', stroke: 'var(--plan-element-line)',
                       label: planLabel(warehouse, layout.coding, item.code),
                       glow: holdsProduct(item, byLabel, shown.sku) };
        if (shown.mode !== 'expiry') {
            return { ...base, fill: typeOf(item).color, used: occupancyOf(item, byLabel).average,
                     title: occupancyTitle(item, byLabel) };
        }
        const light = expiryOf(item, byLabel);
        return { ...base, fill: LIGHT_FILL[light] || 'var(--expiry-none)', used: 0,
                 title: expiryTitle(item, byLabel) };
    };
    const editor = new PlanEditor({
        host: host.querySelector('#homePlan'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, openings: layout.openings, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) }
            : elementLook(item)),
        onSelect: (item) => {
            if (!item || item.entity !== 'ELEMENT') return;
            dialog.innerHTML = elementMarkup(item, typeOf(item).name || '', byLabel);
            dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
            dialog.showModal();
        }
    });
    const dialog = host.querySelector('#levelDialog');
    // A click outside the box closes it, and closing leaves the element free to be chosen again.
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener('close', () => editor.select(null));
    attachPlan3D({ editor, warehouse, typeOf, stock: byLabel });
    editor.setItems([...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                     ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))]);
    host.querySelector('#goInbound').addEventListener('click', () => go('inbound'));
    host.querySelector('#goOutbound').addEventListener('click', () => go('outbound'));
    host.querySelector('#goMovements').addEventListener('click', () => go('movements'));
    host.querySelector('#goIndicators').addEventListener('click', () => go('indicators'));
}
