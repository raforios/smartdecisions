/**
 * The two ways a stocked plan is painted —how full each element is, or how
 * near what it holds is to expiring— and the product search that points out
 * the elements holding a product. The expiry light of each location comes
 * from the service, with the company's ranges; an element shows the worst of
 * its levels. The managers change the ranges here.
 */
import { WmsService, errorText } from './services/WmsService.js';
import { escapeHtml, notify, productMarkup } from './ui.js';
import { getRole } from '../common/js/session/auth.js';

const MANAGERS = ['ADMIN', 'MANAGER'];
const WORST = ['RED', 'YELLOW', 'GREEN'];
export const LIGHT_FILL = { RED: 'var(--expiry-red)', YELLOW: 'var(--expiry-yellow)',
                            GREEN: 'var(--expiry-green)' };
const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

/** The light of an element: the worst of its levels', or null when none has a dated lot. */
export function expiryOf(element, byLabel) {
    const lights = element.locations.map((spot) => byLabel.get(spot.label_id)?.expiry_light);
    return WORST.find((light) => lights.includes(light)) || null;
}

/** Whether any level of an element holds the product. */
export function holdsProduct(element, byLabel, sku) {
    return Boolean(sku) && element.locations.some((spot) =>
        (byLabel.get(spot.label_id)?.items || []).some((item) => item.sku === sku));
}

function productsOf(stock) {
    const found = new Map();
    stock.locations.forEach((location) => location.items.forEach((item) => found.set(item.sku, item)));
    return [...found.values()].sort((one, other) => one.sku.localeCompare(other.sku));
}

function rangesMarkup(ranges) {
    const yellowFrom = ranges.red_days + 1;
    const legend = `<div class="plan-legend">
            <span><i class="is-expiry-green"></i>Más de ${ranges.green_days} días</span>
            <span><i class="is-expiry-yellow"></i>${yellowFrom === ranges.green_days ? ranges.green_days
                : `${yellowFrom} a ${ranges.green_days}`} días</span>
            <span><i class="is-expiry-red"></i>${ranges.red_days} días o menos, o vencido</span>
            <span><i class="is-expiry-none"></i>Sin vencimiento</span></div>`;
    if (!MANAGERS.includes(getRole())) return legend;
    return `${legend}
        <form class="field-row plan-ranges" novalidate>
            <label class="field"><span>Verde con más de (días)</span>
                <input type="number" name="green" min="1" step="1" value="${ranges.green_days}" required></label>
            <label class="field"><span>Rojo con (días o menos)</span>
                <input type="number" name="red" min="0" step="1" value="${ranges.red_days}" required></label>
            <div class="form-actions"><button type="submit" class="btn btn-save" data-btn-icon="save">Guardar rangos</button></div>
        </form>`;
}

function foundMarkup(stock, sku) {
    const rows = stock.locations.flatMap((location) => location.items
        .filter((item) => item.sku === sku).map((item) => ({ ...item, code: location.code })))
        .sort((one, other) => one.code.localeCompare(other.code, 'es', { numeric: true }));
    if (!rows.length) return '<p class="muted small">Ese producto no está en este almacén.</p>';
    const total = rows.reduce((sum, one) => sum + one.quantity, 0);
    return `<p class="muted small">${productMarkup(rows[0])}: ${number(total)} u. en ${rows.length}
            ${rows.length === 1 ? 'ubicación' : 'ubicaciones'}, resaltadas en el plano.</p>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Ubicación</th><th>Lote</th><th>Vencimiento</th><th>Cantidad</th></tr></thead>
            <tbody>${rows.map((one) => `<tr><td><span class="code">${escapeHtml(one.code)}</span></td>
                <td>${escapeHtml(one.lot || '—')}</td><td>${escapeHtml(one.expiry_date || '—')}</td>
                <td>${number(one.quantity)} u.</td></tr>`).join('')}</tbody></table></div>`;
}

/**
 * Puts the view buttons and the product search above a stocked plan.
 *
 * @param {HTMLElement} host - Where the tools go.
 * @param {object} options
 * @param {object} options.stock - The warehouse's stock, with its expiry ranges.
 * @param {Function} options.onChange - ({mode, sku}), to paint the plan again.
 * @param {Function} options.onRanges - After the ranges were kept, to read the stock again.
 * @returns {{mode: string, sku: string}} - What the plan shows now.
 */
export function attachPlanFinder(host, { stock, onChange, onRanges }) {
    const state = { mode: 'occupancy', sku: '' };
    const products = productsOf(stock);
    host.innerHTML = `
        <div class="plan-finder">
            <div class="plan-views" role="group" aria-label="Qué muestra el plano">
                <button type="button" class="btn btn-small btn-primary" data-mode="occupancy">Ocupación</button>
                <button type="button" class="btn btn-small btn-ghost" data-mode="expiry">Vencimientos</button>
            </div>
            <label class="field"><span>Buscar producto</span>
                <input type="search" name="product" list="planProducts" placeholder="Código o nombre" maxlength="80"
                       autocomplete="off"></label>
            <datalist id="planProducts">${products.map((one) =>
                `<option value="${escapeHtml(one.sku)}">${escapeHtml(one.name || '')}</option>`).join('')}</datalist>
        </div>
        <div class="plan-ranges-host" hidden>${rangesMarkup(stock.expiry_ranges)}</div>
        <div class="plan-found" hidden></div>`;
    const rangesHost = host.querySelector('.plan-ranges-host');
    const found = host.querySelector('.plan-found');

    host.querySelectorAll('[data-mode]').forEach((button) => button.addEventListener('click', () => {
        state.mode = button.dataset.mode;
        host.querySelectorAll('[data-mode]').forEach((one) => {
            one.classList.toggle('btn-primary', one === button);
            one.classList.toggle('btn-ghost', one !== button);
        });
        rangesHost.hidden = state.mode !== 'expiry';
        onChange(state);
    }));
    host.querySelector('[name=product]').addEventListener('input', (event) => {
        const written = event.target.value.trim().toLowerCase();
        const match = products.find((one) => one.sku.toLowerCase() === written)
            || (written.length > 1 ? products.find((one) => (one.name || '').toLowerCase().includes(written)
                                                    || one.sku.toLowerCase().includes(written)) : null);
        state.sku = written && match ? match.sku : '';
        found.hidden = !written;
        found.innerHTML = !written ? '' : state.sku ? foundMarkup(stock, state.sku)
            : '<p class="muted small">Ningún producto de este almacén coincide.</p>';
        onChange(state);
    });
    const form = host.querySelector('.plan-ranges');
    if (form) form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const button = form.querySelector('[type=submit]');
        button.disabled = true;
        try {
            await WmsService.saveExpiryRanges({ green_days: Number(form.green.value),
                                                red_days: Number(form.red.value) });
            notify('Rangos de vencimiento guardados.', 'success');
            onRanges();
        } catch (error) {
            notify(errorText(error, 'No se pudieron guardar los rangos.'), 'error');
            button.disabled = false;
        }
    });
    return state;
}
