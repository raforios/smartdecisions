/**
 * The two ways a stocked plan is painted —how full each element is, or how
 * near what it holds is to expiring— and the product search that points out
 * the elements holding every product that matches. The expiry light of
 * each location comes from the service, with the company's ranges; an
 * element shows the worst of its levels. The managers change the ranges here.
 */
import { WmsService, errorText } from './services/WmsService.js';
import { escapeHtml, notify, productMarkup } from './ui.js';
import { getRole } from '../common/js/session/auth.js';
import { occupancyOf, occupancyTitle } from './plan.js';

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

/** Whether any level of an element holds one of the products. */
export function holdsProduct(element, byLabel, skus) {
    return skus.size > 0 && element.locations.some((spot) =>
        (byLabel.get(spot.label_id)?.items || []).some((item) => skus.has(item.sku)));
}

/** Text as the search compares it: no case and no accents. */
export const plainText = (text) => String(text || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

/**
 * The products that match what is written: the one whose code it is, or
 * every one whose code or name holds it, without minding case or accents.
 * The more is written, the fewer remain.
 *
 * @param {Array<{sku: string, name: string}>} products - Where to look.
 * @param {string} written - What was written.
 * @returns {Array} - The matches, in the order given.
 */
export function matchProducts(products, written) {
    const wanted = plainText(written).trim();
    if (!wanted) return [];
    const exact = products.filter((one) => plainText(one.sku) === wanted);
    if (exact.length) return exact;
    return products.filter((one) => plainText(one.sku).includes(wanted) || plainText(one.name).includes(wanted));
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** Today, as the warehouse lives it, at midnight UTC: days between dates are whole. */
function todayUtc() {
    const now = new Date();
    return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
}

/**
 * How near a date is to expiring, against the company's ranges, as the
 * service says it for a location: beyond the first range green, within it
 * yellow, at or below the second (and what expired) red.
 *
 * @param {string} date - The expiry, YYYY-MM-DD.
 * @param {{green_days: number, red_days: number}} ranges - The company's ranges.
 * @returns {{light: string, days: number}|null} - Null without a date.
 */
export function expiryLight(date, ranges) {
    if (!date || !ranges) return null;
    const [year, month, day] = date.slice(0, 10).split('-').map(Number);
    const days = Math.round((Date.UTC(year, month - 1, day) - todayUtc()) / DAY_MS);
    const light = days <= ranges.red_days ? 'RED' : days <= ranges.green_days ? 'YELLOW' : 'GREEN';
    return { light, days };
}

/** The expiry of a stop as the guide shows it: its date, its light and the days it has left. */
export function expiryChip(date, ranges) {
    const found = expiryLight(date, ranges);
    if (!found) return date ? `vence ${escapeHtml(date)}` : '';
    const left = found.days < 0 ? `vencido hace ${-found.days} ${found.days === -1 ? 'día' : 'días'}`
        : found.days === 0 ? 'vence hoy' : `${found.days} ${found.days === 1 ? 'día' : 'días'}`;
    return `<span class="expiry-chip is-expiry-${found.light.toLowerCase()}">vence ${escapeHtml(date)} · ${left}</span>`;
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

/**
 * How an element of a stocked plan is painted for what the finder shows: its
 * type's colour and how full it is, or the light of what expires first in it;
 * glowing when it holds the product searched.
 *
 * @param {object} element - The element of the layout.
 * @param {Map} byLabel - The stock of each location by its label.
 * @param {{mode: string, skus: Set<string>}} shown - What the finder shows.
 * @param {object} base - The look of the element otherwise: its fill, stroke and label.
 */
export function stockedLook(element, byLabel, shown, base) {
    const look = { kind: 'element', ...base, glow: holdsProduct(element, byLabel, shown.skus) };
    if (shown.mode !== 'expiry') {
        return { ...look, used: occupancyOf(element, byLabel).average, title: occupancyTitle(element, byLabel) };
    }
    return { ...look, fill: LIGHT_FILL[expiryOf(element, byLabel)] || 'var(--expiry-none)', used: 0,
             title: expiryTitle(element, byLabel) };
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

function foundMarkup(stock, matches) {
    const skus = new Set(matches.map((one) => one.sku));
    const rows = stock.locations.flatMap((location) => location.items
        .filter((item) => skus.has(item.sku)).map((item) => ({ ...item, code: location.code })))
        .sort((one, other) => one.sku.localeCompare(other.sku)
            || one.code.localeCompare(other.code, 'es', { numeric: true }));
    const total = rows.reduce((sum, one) => sum + one.quantity, 0);
    const places = new Set(rows.map((one) => one.code)).size;
    return `<p class="muted small">${matches.length === 1 ? productMarkup(matches[0])
            : `${matches.length} productos`}: ${number(total)} u. en ${places}
            ${places === 1 ? 'ubicación' : 'ubicaciones'}, resaltadas en el plano.</p>
        <div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Producto</th><th>Ubicación</th><th>Lote</th><th>Vencimiento</th><th>Cantidad</th></tr></thead>
            <tbody>${rows.map((one) => `<tr><td>${productMarkup(one)}</td>
                <td><span class="code">${escapeHtml(one.code)}</span></td>
                <td>${escapeHtml(one.lot || '—')}</td><td>${escapeHtml(one.expiry_date || '—')}</td>
                <td>${number(one.quantity)} u.</td></tr>`).join('')}</tbody></table></div>`;
}

/**
 * Puts the view buttons and the product search above a stocked plan.
 *
 * @param {HTMLElement} host - Where the tools go.
 * @param {object} options
 * @param {object} options.stock - The warehouse's stock, with its expiry ranges.
 * @param {Function} options.onChange - ({mode, skus}), to paint the plan again.
 * @param {Function} options.onRanges - After the ranges were kept, to read the stock again.
 * @returns {{mode: string, skus: Set<string>}} - What the plan shows now.
 */
export function attachPlanFinder(host, { stock, onChange, onRanges }) {
    const state = { mode: 'occupancy', skus: new Set() };
    const products = productsOf(stock);
    host.innerHTML = `
        <div class="plan-finder">
            <div class="plan-views" role="group" aria-label="Qué muestra el plano">
                <button type="button" class="btn btn-small btn-primary" data-mode="occupancy">Ocupación</button>
                <button type="button" class="btn btn-small btn-ghost" data-mode="expiry">Vencimientos</button>
            </div>
            <label class="field"><span>Buscar producto</span>
                <input type="search" name="product" placeholder="Código o parte del nombre" maxlength="80"
                       autocomplete="off"></label>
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
        const written = event.target.value.trim();
        const matches = matchProducts(products, written);
        state.skus = new Set(matches.map((one) => one.sku));
        found.hidden = !written;
        found.innerHTML = !written ? '' : matches.length ? foundMarkup(stock, matches)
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
