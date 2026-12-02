/**
 * The walk of the initial load from the portal, as the app does it: the
 * location is chosen on the plan or by its code, the product by its code or
 * part of its name —or from what is still to place—, then its lot and how
 * many, and it is registered. The location stays for the next product. What
 * goes beyond what is still to place of the product and lot is a surplus:
 * it goes only once confirmed. The plan's search shows where a product
 * already is.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { elementTypes, warehouseLayout } from '../store.js';
import { escapeHtml, notify, productMarkup } from '../ui.js';
import { PlanEditor } from '../plan.js';
import { attachPlanFinder, matchProducts, stockedLook } from '../planFinder.js';
import { aislePart, planLabel } from '../codes.js';

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });
const EPSILON = 0.0005;
// The matches listed under the product search; writing more narrows them.
const LISTED = 8;
// A location's code as written by hand: no case, spaces or separators.
const plainCode = (code) => String(code || '').toUpperCase().replace(/[\s\-._/]/g, '');

/** The lots of a product still to place in the initial load. */
const lotsOf = (load, sku) => load.lines.filter((line) => line.sku === sku && line.to_place > EPSILON);

/** What is still to place of a product and lot, in units. */
const leftOf = (load, sku, lot) => load.lines
    .filter((line) => line.sku === sku && (line.lot || null) === (lot || null))
    .reduce((sum, line) => sum + line.to_place, 0);

function locationMarkup(state) {
    if (!state.element) {
        return `<p class="muted small">Selecciona un elemento en el plano o escribe el código de la ubicación.</p>`;
    }
    return `<div class="walk-levels" role="group" aria-label="Niveles del elemento">${state.element.locations.map((spot) =>
        `<button type="button" class="btn btn-small ${state.spot?.label_id === spot.label_id ? 'btn-primary' : 'btn-ghost'}"
            data-spot="${escapeHtml(spot.label_id)}">${escapeHtml(spot.code)}</button>`).join('')}</div>`;
}

function productListMarkup(matches) {
    if (!matches.length) return '<p class="muted small">Ningún producto del catálogo coincide.</p>';
    return `<div class="walk-matches">${matches.slice(0, LISTED).map((one, index) =>
        `<button type="button" class="btn btn-ghost btn-small" data-match="${index}">${productMarkup(one)}</button>`).join('')}
        ${matches.length > LISTED ? `<p class="muted small">Y ${matches.length - LISTED} más: escribe más letras.</p>` : ''}</div>`;
}

function quantityMarkup(state, load) {
    const product = state.product;
    const lots = lotsOf(load, product.sku);
    const packs = product.factor > 1;
    return `<p><strong>${productMarkup(product)}</strong></p>
        ${lots.length ? `<p class="muted small">${lots.length === 1 ? 'Lote que envió VENDER' : 'Elige el lote'}</p>
            <div class="walk-lots" role="group" aria-label="Lotes">${lots.map((line, index) => {
                const on = !state.otherLot && (line.lot || null) === (state.lot || null) && state.lotChosen;
                return `<button type="button" class="btn btn-small ${on ? 'btn-primary' : 'btn-ghost'}" data-lot="${index}">
                    ${escapeHtml(line.lot || 'Sin lote')}, faltan ${number(line.to_place)} u.</button>`;
            }).join('')}</div>`
            : '<p class="muted small">VENDER no envió nada por ubicar de este producto: lo que registres queda como diferencia.</p>'}
        <label class="field"><span>Otro lote</span>
            <input type="text" name="otherLot" maxlength="60" value="${escapeHtml(state.otherLot)}"
                placeholder="Si el lote de la caja es otro" ${state.noLot ? 'disabled' : ''}></label>
        <label class="checkbox"><input type="checkbox" name="noLot" ${state.noLot ? 'checked' : ''}> El producto no tiene lote</label>
        <div class="field-row">
            <label class="field"><span>Cantidad encontrada</span>
                <input type="number" name="quantity" min="0" step="any" inputmode="decimal" required></label>
            ${packs ? `<label class="field"><span>En</span><select name="presentation">
                <option value="UNIT">Unidades</option>
                <option value="PACKAGE">Paquetes de ${number(product.factor)} u.</option></select></label>` : ''}
        </div>
        <div class="walk-surplus" hidden></div>
        <div class="form-actions">
            <button type="button" class="btn btn-ghost" data-btn-icon="close" id="walkCancel">Otro producto</button>
            <button type="button" class="btn btn-save" data-btn-icon="save" id="walkSave">Registrar</button>
        </div>`;
}

/**
 * Puts the walk of a warehouse's initial load in a host.
 *
 * @param {HTMLElement} host - Where the walk goes.
 * @param {object} options
 * @param {object} options.warehouse - The warehouse walked.
 * @param {Function} options.load - The initial load as it stands now.
 * @param {Function} options.onFound - After something was registered, to read the load again.
 * @returns {Promise<{placeLine: Function, refresh: Function}>} - To start from a line
 *     still to place, and to read the plan again after a correction.
 */
export async function attachWalk(host, { warehouse, load, onFound }) {
    host.innerHTML = '<p class="muted">Cargando el plano…</p>';
    const [types, layout, catalog] = await Promise.all([
        elementTypes(), warehouseLayout(warehouse), WmsService.listProducts().then((one) => one.items)]);
    let stock = await WmsService.warehouseStock(warehouse.id);
    let byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
    const products = catalog.filter((one) => one.active);
    const spots = layout.elements.flatMap((element) => element.locations.map((spot) => ({ element, spot })));
    const typeOf = (element) => types.find((one) => one.code === element.type) || {};
    const state = { element: null, spot: null, product: null, lot: null, lotChosen: false, otherLot: '', noLot: false };

    host.innerHTML = `
        <div class="plan-layout">
            <section class="card plan-card"><div id="walkFinder"></div><div class="plan-host" id="walkPlan"></div></section>
            <aside class="card plan-panel">
                <h3>1. Ubicación</h3>
                <label class="field"><span>Código de la ubicación</span>
                    <input type="search" name="spotCode" maxlength="40" autocomplete="off" placeholder="O selecciónala en el plano"></label>
                <div id="walkLocation"></div>
                <h3>2. Producto</h3>
                <div id="walkProduct"></div>
            </aside>
        </div>`;
    const panel = host.querySelector('.plan-panel');
    const locationHost = host.querySelector('#walkLocation');
    const productHost = host.querySelector('#walkProduct');
    const codeInput = host.querySelector('[name=spotCode]');

    // The finder searches the stock it is given: it is put again after each registration.
    const finder = () => attachPlanFinder(host.querySelector('#walkFinder'), {
        stock, onChange: () => editor.render(), onRanges: () => onFound() });
    let shown = finder();
    const editor = new PlanEditor({
        host: host.querySelector('#walkPlan'), width: layout.warehouse.width_m, length: layout.warehouse.length_m,
        outline: layout.warehouse.outline, openings: layout.openings, locked: true,
        look: (item) => (item.entity === 'AISLE'
            ? { kind: 'aisle', fill: 'var(--plan-aisle)', stroke: 'var(--plan-aisle-line)', label: aislePart(layout.coding, item) }
            : stockedLook(item, byLabel, shown, {
                fill: typeOf(item).color,
                stroke: state.element?.id === item.id ? 'var(--plan-selected)' : 'var(--plan-element-line)',
                label: planLabel(layout.warehouse, layout.coding, item.code) })),
        onSelect: (item) => {
            if (!item || item.entity !== 'ELEMENT') return;
            chooseElement(item, item.locations.length === 1 ? item.locations[0] : null);
        }
    });
    editor.setItems([...layout.aisles.map((one) => ({ ...one, entity: 'AISLE' })),
                     ...layout.elements.map((one) => ({ ...one, entity: 'ELEMENT' }))]);

    function chooseElement(element, spot) {
        state.element = element;
        state.spot = spot;
        if (spot) codeInput.value = spot.code;
        paintLocation();
        editor.render();
    }

    function paintLocation() {
        locationHost.innerHTML = locationMarkup(state);
        locationHost.querySelectorAll('[data-spot]').forEach((button) => button.addEventListener('click', () =>
            chooseElement(state.element, state.element.locations.find((one) => one.label_id === button.dataset.spot))));
    }

    function paintProduct() {
        if (state.product) {
            productHost.innerHTML = quantityMarkup(state, load());
            wireQuantity();
            return;
        }
        productHost.innerHTML = `<label class="field"><span>Código o parte del nombre</span>
                <input type="search" name="productSearch" maxlength="80" autocomplete="off"></label>
            <div id="walkMatches"></div>
            <p class="muted small">También puedes usar «Ubicar» en una fila de lo que falta.</p>`;
        const search = productHost.querySelector('[name=productSearch]');
        const list = productHost.querySelector('#walkMatches');
        search.addEventListener('input', () => {
            const matches = matchProducts(products, search.value);
            list.innerHTML = search.value.trim() ? productListMarkup(matches) : '';
            list.querySelectorAll('[data-match]').forEach((button) => button.addEventListener('click', () =>
                chooseProduct(matches[Number(button.dataset.match)])));
        });
    }

    function chooseProduct(product, lot) {
        const lots = lotsOf(load(), product.sku);
        const given = lot !== undefined ? { lot } : lots.length === 1 ? lots[0] : null;
        Object.assign(state, { product, otherLot: '', lotChosen: Boolean(given), lot: given ? given.lot || null : null,
                               noLot: Boolean(given) && !given.lot });
        paintProduct();
        productHost.querySelector('[name=quantity]')?.focus();
    }

    function wireQuantity() {
        const lots = lotsOf(load(), state.product.sku);
        productHost.querySelectorAll('[data-lot]').forEach((button) => button.addEventListener('click', () => {
            const line = lots[Number(button.dataset.lot)];
            Object.assign(state, { lot: line.lot || null, lotChosen: true, otherLot: '', noLot: !line.lot });
            paintProduct();
        }));
        productHost.querySelector('[name=otherLot]').addEventListener('input', (event) => {
            state.otherLot = event.target.value;
            state.lotChosen = false;
            productHost.querySelectorAll('[data-lot]').forEach((one) => one.classList.replace('btn-primary', 'btn-ghost'));
        });
        productHost.querySelector('[name=noLot]').addEventListener('change', (event) => {
            Object.assign(state, { noLot: event.target.checked, lot: null, lotChosen: event.target.checked, otherLot: '' });
            paintProduct();
        });
        productHost.querySelector('#walkCancel').addEventListener('click', () => {
            state.product = null;
            paintProduct();
        });
        productHost.querySelector('#walkSave').addEventListener('click', () => register(false));
    }

    /** What the form says: the lot, how many and in what, or why it cannot go yet. */
    function reading() {
        const quantity = Number(productHost.querySelector('[name=quantity]').value);
        const packages = productHost.querySelector('[name=presentation]')?.value === 'PACKAGE';
        const lot = state.noLot ? null : state.otherLot.trim() || (state.lotChosen ? state.lot : null);
        if (!state.spot) return { error: 'Elige la ubicación: en el plano o por su código.' };
        if (!(quantity > 0)) return { error: 'Escribe la cantidad encontrada.' };
        if (!state.noLot && !lot) return { error: 'Elige el lote, escríbelo o marca «El producto no tiene lote».' };
        return { quantity, packages, lot, units: packages ? quantity * state.product.factor : quantity };
    }

    async function register(confirmed) {
        const read = reading();
        if (read.error) {
            notify(read.error, 'error');
            return;
        }
        const left = leftOf(load(), state.product.sku, read.lot);
        if (!confirmed && read.units - left > EPSILON) {
            askSurplus(read, left);
            return;
        }
        const button = productHost.querySelector('#walkSave');
        const done = window.SD_UI.setButtonBusy(button, 'Registrando…');
        let result;
        try {
            result = await WmsService.registerFound({
                label_id: state.spot.label_id, sku: state.product.sku, lot: read.lot,
                units: read.packages ? 0 : read.quantity, packages: read.packages ? read.quantity : 0,
                confirm_surplus: confirmed });
        } catch (error) {
            done();
            // Someone else registered meanwhile: what is left is less than shown.
            if (error.code === 'SURPLUS_NOT_CONFIRMED') {
                await onFound();
                askSurplus(read, leftOf(load(), state.product.sku, read.lot));
                return;
            }
            notify(errorText(error, 'No se pudo registrar.'), 'error');
            return;
        }
        notify(`Registrado: ${number(result.quantity)} u. de ${result.sku} en ${result.code}`
            + (result.surplus > EPSILON && result.to_place <= EPSILON ? `; ${number(result.surplus)} u. de más quedan como diferencia.`
                : result.to_place > EPSILON ? `; faltan ${number(result.to_place)} u. de ese lote.`
                    : '; ese lote ya no tiene nada por ubicar.'), 'success');
        state.product = null;
        await onFound();
        await refresh();
        paintProduct();
        productHost.querySelector('[name=productSearch]')?.focus();
    }

    /** What each location holds, read again for the plan and its search. */
    async function refresh() {
        stock = await WmsService.warehouseStock(warehouse.id);
        byLabel = new Map(stock.locations.map((one) => [one.label_id, one]));
        shown = finder();
        editor.render();
    }

    /** More than what is still to place: a difference only if the user says so. */
    function askSurplus(read, left) {
        const box = productHost.querySelector('.walk-surplus');
        box.hidden = false;
        box.innerHTML = `<p><strong>Son ${number(read.units)} u. y faltan ${number(left)} u.</strong> de ese producto y lote:
                ${number(read.units - left)} u. quedarían como diferencia de más para mostrarle a VENDER.</p>
            <div class="form-actions">
                <button type="button" class="btn btn-ghost" id="surplusNo">Corregir la cantidad</button>
                <button type="button" class="btn btn-primary" id="surplusYes">Registrar con la diferencia</button>
            </div>`;
        box.querySelector('#surplusNo').addEventListener('click', () => {
            box.hidden = true;
            productHost.querySelector('[name=quantity]').focus();
        });
        box.querySelector('#surplusYes').addEventListener('click', () => {
            box.hidden = true;
            register(true);
        });
    }

    codeInput.addEventListener('input', () => {
        const written = plainCode(codeInput.value);
        const found = written && spots.find(({ spot }) => plainCode(spot.code) === written);
        if (found) chooseElement(found.element, found.spot);
        else if (state.spot) {
            state.spot = null;
            paintLocation();
        }
    });
    paintLocation();
    paintProduct();
    return {
        refresh,
        /** A line still to place: its product and lot, waiting for the location and how many. */
        placeLine(line) {
            const product = products.find((one) => one.sku === line.sku) || { sku: line.sku, name: line.name, factor: 1 };
            chooseProduct(product, line.lot || null);
            panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    };
}
