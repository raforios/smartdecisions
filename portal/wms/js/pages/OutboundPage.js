/**
 * Dispatch orders: what VENDER asked to send out of the warehouse (the one
 * matched to its VENDER code), with the locations each product was set
 * aside in (the lot asked for first, then the oldest expiry), picked
 * product by product like a shopping list. A part set aside of another lot
 * says so; an order that could not be set aside whole is an inventory break.
 */
import { WmsService, errorText, reasonText, rejectedText } from '../services/WmsService.js';
import { elementTypes, listFacilities, listWarehouses, warehouseLayout } from '../store.js';
import { escapeHtml, productMarkup, notify, selection, stamp } from '../ui.js';
import { PlanEditor } from '../plan.js';
import { aislePart, planLabel } from '../codes.js';
import { sampleOrder } from '../samples.js';

const STATUS = {
    RECEIVED: ['Recibido', 'badge-info'], IN_PROGRESS: ['En proceso', 'badge-warn'],
    COMPLETED: ['Ejecutado', 'badge-done'], SHORT: ['Con faltante', 'badge-danger']
};
const leftOf = (line) => Math.round((line.locations.reduce((sum, one) => sum + one.quantity - one.picked, 0)) * 1000) / 1000;

function ordersMarkup(orders, selectedId) {
    return orders.map((one) => {
        const [label, badge] = STATUS[one.status];
        return `<tr data-id="${escapeHtml(one.order_id)}" class="${one.order_id === selectedId ? 'is-selected' : ''}">
            <td><strong>${escapeHtml(one.order_id)}</strong></td><td>${escapeHtml(one.supplier_name)}</td>
            <td>${escapeHtml(one.description || '—')}</td><td>${stamp(one.received_at)}</td>
            <td><span class="badge ${badge}">${label}</span>
                ${one.inventory_break ? ' <span class="badge badge-danger">Quiebre de inventario</span>' : ''}</td></tr>`;
    }).join('') || '<tr class="empty-row"><td colspan="5">Todavía no llegaron pedidos de salida para este almacén.</td></tr>';
}

/** Where else the line's product is: each location of the warehouse holding it, with how much it holds. */
function elsewhere(line, stock) {
    const reserved = new Set(line.locations.map((spot) => spot.label_id));
    return stock.locations.flatMap((location) => location.items
        .filter((item) => item.sku === line.sku && !reserved.has(location.label_id))
        .map((item) => ({ label: location.label_id, code: location.code, lot: item.lot, quantity: item.quantity })));
}

function listMarkup(order, stock) {
    if (!order) return '<p class="muted">Selecciona un pedido para ver su lista.</p>';
    return `
        ${order.inventory_break ? `<p class="site-problem">Quiebre de inventario: no hay existencias para todo lo
            que pide este pedido. VENDER lo recibe como faltante.</p>` : ''}
        <ul class="pick-list">${order.lines.map((line) => {
            const left = leftOf(line);
            const done = left <= 0;
            return `<li class="${done ? 'is-done' : ''}" data-line="${line.line_number}">
                <div class="pick-head">
                    <strong>${productMarkup(line)}</strong>
                    <span>${line.quantity} u.${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ''}</span>
                    ${line.packages ? `<span class="muted small">${line.packages} paq. + ${line.units} u.</span>` : ''}
                    ${line.shortage > 0 ? `<span class="badge badge-danger">Faltan ${line.shortage}</span>` : ''}
                </div>
                <ol class="pick-spots">${line.locations.map((spot) => `
                    <li><span class="code">${escapeHtml(spot.code)}</span>
                        ${spot.lot ? `lote ${escapeHtml(spot.lot)}` : ''}${spot.expiry_date ? ` · vence ${escapeHtml(spot.expiry_date)}` : ''}
                        ${line.lot && spot.lot !== line.lot ? '<span class="badge badge-warn">otro lote</span>' : ''}
                        · <strong>${spot.quantity} u.</strong>
                        ${spot.picked > 0 ? `<span class="muted">(sacado ${spot.picked})</span>` : ''}</li>`).join('')
                    || '<li class="muted">Nada apartado: no hay existencias.</li>'}</ol>
                ${done ? `<p class="muted small">${line.picked > 0 ? `Sacado: ${line.picked} u.` : ''}</p>` : `
                <div class="form-actions">
                    <label class="field"><span>Sacado (u.)</span>
                        <input type="number" name="q${line.line_number}" min="0" step="1" value="${left}"></label>
                    ${elsewhere(line, stock).length ? `<label class="field"><span>Sacado de</span>
                        <select name="from${line.line_number}"><option value="">Lo apartado</option>
                        ${elsewhere(line, stock).map((spot) => `<option value="${escapeHtml(spot.label)}">${escapeHtml(spot.code)}
                            ${spot.lot ? `· lote ${escapeHtml(spot.lot)}` : ''} · ${spot.quantity} u.</option>`).join('')}
                        </select></label>` : ''}
                    <button type="button" class="btn btn-save btn-small pick" data-btn-icon="check">Sacado</button>
                </div>`}
            </li>`;
        }).join('')}</ul>`;
}

export async function mountOutbound(host, { go, view }) {
    const facilities = await listFacilities();
    const facility = facilities.find((one) => one.id === selection.facility) || facilities[0];
    if (!facility) {
        host.innerHTML = '<div class="card"><p>Primero crea una instalación.</p></div>';
        return;
    }
    selection.facility = facility.id;
    const warehouses = await listWarehouses(facility.id);
    const current = warehouses.find((one) => one.id === selection.warehouse) || warehouses[0];
    if (!current) {
        host.innerHTML = '<div class="card"><p>Esta instalación todavía no tiene almacenes.</p></div>';
        return;
    }
    selection.warehouse = current.id;
    const [types, layout, orders, stock] = await Promise.all([
        elementTypes(), warehouseLayout(current),
        WmsService.listOutbound(current.id).then((answer) => answer.items),
        WmsService.warehouseStock(current.id)]);
    const warehouse = layout.warehouse;
    let selectedId = sessionStorage.getItem('wms_order');
    let order = orders.find((one) => one.order_id === selectedId) || null;

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Salidas · ${escapeHtml(facility.name)}</h1>
            <p>Los pedidos que VENDER envió para este almacén${current.vender_code ? ` (su almacén ${escapeHtml(current.vender_code)})` : ''},
               con las ubicaciones de cada producto: primero el lote pedido y, si no alcanza, lo que vence antes.
               Marca cada producto al sacarlo, como una lista de compras; si lo sacas de otra ubicación, elígela
               en «Sacado de» y lo apartado pasa a esa.</p>
        </div>
        <label class="field warehouse-pick"><span>Almacén</span>
            <select id="warehousePick">${warehouses.map((one) => `<option value="${escapeHtml(one.id)}"
                ${one.id === current.id ? 'selected' : ''}>${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}
            </select></label>
        </header>
        <section class="card">
            <div class="form-actions">
                <button type="button" class="btn btn-secondary" data-btn-icon="plus" id="simulate">Simular un pedido de VENDER</button>
            </div>
            <div class="table-wrapper"><table class="data-table">
                <thead><tr><th>N.º</th><th>Proveedor</th><th>Descripción</th><th>Llegó</th><th>Estado</th></tr></thead>
                <tbody id="orderRows">${ordersMarkup(orders, selectedId)}</tbody>
            </table></div>
        </section>
        <div class="plan-layout">
            <section class="card plan-card"><div class="plan-host" id="planHost"></div></section>
            <aside class="card plan-panel" id="pickPanel">${listMarkup(order, stock)}</aside>
        </div>`;

    const reload = () => mountOutbound(host, { go, view });
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const editor = new PlanEditor({
        host: host.querySelector('#planHost'), width: warehouse.width_m, length: warehouse.length_m,
        outline: warehouse.outline, locked: true,
        look: (item) => {
            if (item.entity === 'AISLE') {
                return { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) };
            }
            const wanted = order && order.lines.some((line) => line.locations.some((spot) =>
                item.locations.some((one) => one.label_id === spot.label_id) && spot.quantity > spot.picked));
            return { kind: 'element', fill: wanted ? 'var(--plan-selected)' : typeOf(item).color,
                     stroke: wanted ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                     label: `${planLabel(warehouse, layout.coding, item.code)}${wanted ? ' ★' : ''}`,
                     title: item.locations.map((spot) => spot.code).join(', ') };
        }
    });
    const items = [...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                   ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))];
    editor.setItems(items);

    function wirePicks() {
        host.querySelectorAll('.pick-list .pick').forEach((button) => {
            button.addEventListener('click', async () => {
                const item = button.closest('li[data-line]');
                const lineNumber = Number(item.dataset.line);
                const quantity = Number(String(item.querySelector(`input[name="q${lineNumber}"]`).value).replace(',', '.')) || 0;
                if (quantity <= 0) return;
                const from = item.querySelector(`select[name="from${lineNumber}"]`)?.value;
                try {
                    const result = await WmsService.pick(order.order_id, { line_number: lineNumber, quantity,
                                                                           ...(from ? { from_location: from } : {}) });
                    notify(result.status === 'COMPLETED' ? 'Pedido ejecutado completo.'
                        : result.status === 'SHORT' ? 'Pedido ejecutado con faltante: quiebre de inventario.'
                            : 'Producto marcado como sacado.', result.status === 'SHORT' ? 'error' : 'success');
                } catch (error) {
                    notify(errorText(error, 'El servicio no respondió: no se registró la salida.'), 'error');
                    return;
                }
                await reload();
            });
        });
    }
    wirePicks();

    host.querySelector('#orderRows').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        selectedId = row.dataset.id;
        sessionStorage.setItem('wms_order', selectedId);
        order = orders.find((one) => one.order_id === selectedId);
        host.querySelector('#orderRows').innerHTML = ordersMarkup(orders, selectedId);
        host.querySelector('#pickPanel').innerHTML = listMarkup(order, stock);
        editor.render();
        wirePicks();
    });
    host.querySelector('#simulate').addEventListener('click', async (event) => {
        const done = window.SD_UI.setButtonBusy(event.currentTarget, 'Enviando…');
        try {
            if (!current.vender_code) {
                notify('Este almacén no está asociado a uno de VENDER: asócialo en «Plano de la instalación».', 'error');
                return;
            }
            const accepted = await WmsService.sendOutbound(sampleOrder(current.vender_code), `SIM-${Date.now()}`);
            if (!accepted.order_id) {
                notify(`No entró el pedido: ${accepted.reason ? reasonText(accepted.reason)
                    : rejectedText(accepted.lines_rejected)}.`, 'error');
                return;
            }
            sessionStorage.setItem('wms_order', accepted.order_id);
            const aside = accepted.lines_rejected.length ? ` Apartadas: ${rejectedText(accepted.lines_rejected)}.` : '';
            notify(`Llegó el pedido ${accepted.order_id}.${aside}`, aside ? 'info' : 'success');
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el pedido no llegó.'), 'error');
            return;
        } finally {
            done();
        }
        await reload();
    });
    host.querySelector('#warehousePick').addEventListener('change', (event) => {
        selection.warehouse = event.target.value;
        reload();
    });
}
