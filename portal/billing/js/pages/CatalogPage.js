/**
 * CatalogPage — the SKUs and their batches.
 *
 * The catalog stores no price: the one shown is that of the batch that will go
 * out next, and expanding a product shows all its batches in the order they
 * will be sold, with their expiry and cost. A batch is repriced right there.
 */
import { BillingService, UNIT_LABELS, errorText } from '../services/BillingService.js';
import { escapeHtml, money, notify, setBusy, shortDate, rowIcon } from '../ui.js';

/** A batch closer than these days to expiry asks for action before it is too late. */
const EXPIRY_WARNING_DAYS = 60;

let products = [];

function daysTo(isoDate) {
    if (!isoDate) return null;
    const target = new Date(`${isoDate}T00:00:00`);
    return Math.round((target - new Date().setHours(0, 0, 0, 0)) / 86400000);
}

function expiryChip(isoDate) {
    const days = daysTo(isoDate);
    if (days === null) return '<span class="badge badge-muted">sin fecha</span>';
    if (days < 0) return `<span class="badge badge-danger">vencido ${shortDate(isoDate)}</span>`;
    if (days <= EXPIRY_WARNING_DAYS) {
        return `<span class="badge badge-warn">${shortDate(isoDate)} · ${days} d</span>`;
    }
    return `<span class="badge badge-info">${shortDate(isoDate)}</span>`;
}

function rowHtml(product) {
    return `
        <tr class="product-row" data-sku="${escapeHtml(product.sku)}">
            <td>
                <button class="link-toggle" type="button">
                    <strong>${escapeHtml(product.description)}</strong>
                </button>
                <span class="muted">${escapeHtml(product.sku)} · ${
                    escapeHtml(product.laboratory)}</span>
            </td>
            <td class="numeric ${product.below_minimum ? 'warn' : ''}">
                ${money(product.available_quantity, 0)}
                ${product.below_minimum
                    ? `<span class="muted">mín. ${money(product.min_stock, 0)}</span>` : ''}
            </td>
            <td class="numeric">${money(product.sale_price)}
                ${product.suggested_price != null
                    ? `<span class="muted">sugerido ${money(product.suggested_price)}</span>` : ''}</td>
            <td>${product.next_expiry ? expiryChip(product.next_expiry)
                                      : '<span class="muted">—</span>'}</td>
            <td>${product.is_active ? '' : '<span class="badge badge-muted">de baja</span>'}</td>
        </tr>
        <tr class="lots-row detail-row" data-sku="${escapeHtml(product.sku)}" hidden><td colspan="5"></td></tr>`;
}

function render(host, term) {
    const needle = term.trim().toLowerCase();
    const shown = products.filter((product) => !needle
        || product.sku.toLowerCase().includes(needle)
        || product.description.toLowerCase().includes(needle)
        || product.laboratory.toLowerCase().includes(needle));

    host.querySelector('#catalog-body').innerHTML = shown.length
        ? shown.map(rowHtml).join('')
        : '<tr class="empty-row"><td colspan="5">Sin resultados.</td></tr>';
    host.querySelector('#count').textContent =
        `${shown.length} de ${products.length} productos`;
}

async function showLots(host, sku, holder) {
    holder.innerHTML = '<p class="muted small">Cargando lotes…</p>';
    const product = products.find((one) => one.sku === sku);
    // The supplier's suggested price is the product's; each lot keeps the
    // price the shop actually charges.
    const suggested = `
        <div class="field-row">
            <label class="field"><span>Precio sugerido por el proveedor</span>
                <input type="number" class="suggested" min="0" step="any"
                       value="${product?.suggested_price ?? ''}"></label>
            <button class="btn btn-save btn-small save-suggested" data-btn-icon="check">Guardar</button>
        </div>`;
    try {
        const lots = await BillingService.lots(sku, { only_available: false });
        holder.innerHTML = suggested + (lots.items.length ? `
            <table class="data-table">
                <thead>
                    <tr><th>Lote</th><th>Vence</th><th class="numeric">Quedan</th>
                        <th class="numeric">Costo</th><th class="numeric">Precio</th><th></th></tr>
                </thead>
                <tbody>
                    ${lots.items.map((lot) => `
                        <tr data-lot="${escapeHtml(lot.lot_id)}">
                            <td>${lot.lot_code ? escapeHtml(lot.lot_code)
                                                : '<span class="muted">sin código</span>'}</td>
                            <td>${expiryChip(lot.expiry_date)}</td>
                            <td class="numeric ${lot.quantity_remaining ? '' : 'muted'}">
                                ${money(lot.quantity_remaining, 0)} de ${
                                    money(lot.quantity_received, 0)}</td>
                            <td class="numeric">${money(lot.unit_cost)}</td>
                            <td class="numeric">
                                <input type="number" class="price" min="0.01" step="any"
                                       value="${lot.sale_price}" aria-label="Precio">
                            </td>
                            <td><button type="button" class="btn-icon is-save reprice" data-tip="Guardar precio" aria-label="Guardar precio">${rowIcon('check')}</button></td>
                        </tr>`).join('')}
                </tbody>
            </table>
            <p class="muted small">El costo no se edita: es lo que se pagó, y
               reescribirlo cambiaría el margen de cada venta ya hecha.</p>`
            : '<p class="muted small">Este producto todavía no tiene lotes. Se crean al recibir una compra.</p>');
    } catch (error) {
        holder.innerHTML = `<p class="muted small">${
            escapeHtml(errorText(error, 'No se pudieron leer los lotes.'))}</p>`;
    }
}

/**
 * Paints the catalog and makes it operable.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountCatalog(host) {
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Catálogo</h1>
            <p class="muted">El precio que se ve es el del lote que sale próximo:
               es lo que dice la etiqueta del estante.</p>
        </div></header>

        <section class="card">
            <div class="field-row">
                <label class="field" style="flex: 2 1 260px">
                    <span>Buscar</span>
                    <input type="search" id="filter" placeholder="Código, descripción o laboratorio">
                </label>
                <button class="btn btn-primary" id="new" data-btn-icon="plus">Nuevo producto</button>
            </div>
            <p class="muted small" id="count"></p>

            <div class="table-wrapper">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>Producto</th><th class="numeric">Disponible</th>
                            <th class="numeric">Precio</th><th>Vence</th><th></th>
                        </tr>
                    </thead>
                    <tbody id="catalog-body"></tbody>
                </table>
            </div>
        </section>

        <section class="card" id="new-form" hidden>
            <h3>Nuevo producto</h3>
            <div class="field-row">
                <label class="field"><span>Código (SKU)</span>
                    <input type="text" id="sku" maxlength="40"></label>
                <label class="field" style="flex: 2 1 240px"><span>Descripción</span>
                    <input type="text" id="description" maxlength="300"></label>
            </div>
            <div class="field-row">
                <label class="field"><span>Laboratorio (fabricante)</span>
                    <select id="manufacturer"></select></label>
                <label class="field"><span>Categoría</span>
                    <input type="text" id="category" maxlength="100" list="categories">
                    <datalist id="categories"></datalist></label>
                <label class="field"><span>Unidad</span>
                    <select id="unit">${Object.entries(UNIT_LABELS).map(([code, label]) =>
                        `<option value="${code}">${label}</option>`).join('')}</select></label>
                <label class="field"><span>Código de barras</span>
                    <input type="text" id="barcode" maxlength="60"></label>
                <label class="field"><span>Stock mínimo</span>
                    <input type="number" id="min_stock" min="0" step="any" value="0"></label>
                <label class="field"><span>Precio sugerido por el proveedor</span>
                    <input type="number" id="suggested_price" min="0" step="any"></label>
            </div>
            <button class="btn btn-save" id="create" data-btn-icon="check">Registrar</button>
            <button class="btn btn-cancel" id="cancel" data-btn-icon="close">Cancelar</button>
        </section>`;

    products = (await BillingService.listProducts()).items;
    render(host, '');
    // The laboratory is a registered supplier whose type manufactures.
    const [suppliers, types, categories] = await Promise.all([
        BillingService.listSuppliers().then((page) => page.items),
        BillingService.listSupplierTypes().then((page) => page.items),
        BillingService.listCategories().then((page) => page.items)
    ]);
    const makers = new Set(types.filter((type) => type.is_manufacturer).map((type) => type.id));
    const laboratories = suppliers.filter((supplier) => supplier.is_active
                                          && makers.has(supplier.supplier_type_id));
    host.querySelector('#manufacturer').innerHTML = laboratories.length
        ? laboratories.map((supplier) => `<option value="${supplier.id}">${
            escapeHtml(supplier.name)}</option>`).join('')
        : '<option value="">Registra el laboratorio en Proveedores</option>';
    host.querySelector('#categories').innerHTML = categories.map((category) =>
        `<option value="${escapeHtml(category.name)}"></option>`).join('');

    host.querySelector('#filter').addEventListener('input',
        (event) => render(host, event.target.value));

    host.querySelector('#new').addEventListener('click', () => {
        host.querySelector('#new-form').hidden = false;
        host.querySelector('#sku').focus();
    });
    host.querySelector('#cancel').addEventListener('click', () => {
        host.querySelector('#new-form').hidden = true;
    });

    host.querySelector('#create').addEventListener('click', async (event) => {
        const field = (id) => host.querySelector(`#${id}`).value.trim();
        if (!field('sku') || !field('description') || !field('manufacturer')) {
            notify('Código, descripción y laboratorio son obligatorios.', 'error');
            return;
        }
        const done = setBusy(event.currentTarget, 'Registrando…');
        try {
            await BillingService.createProduct({
                sku: field('sku'),
                description: field('description'),
                manufacturer_id: Number(field('manufacturer')),
                unit: field('unit'),
                category: field('category') || null,
                barcode: field('barcode') || null,
                min_stock: Number(host.querySelector('#min_stock').value) || 0,
                suggested_price: field('suggested_price') === ''
                    ? null : Number(field('suggested_price'))
            });
            notify(`${field('description')} registrado.`, 'success');
            await mountCatalog(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar.'), 'error');
        } finally {
            done();
        }
    });

    host.querySelector('#catalog-body').addEventListener('click', async (event) => {
        const toggle = event.target.closest('.link-toggle');
        if (toggle) {
            const row = toggle.closest('tr');
            const lots = row.nextElementSibling;
            lots.hidden = !lots.hidden;
            if (!lots.hidden && !lots.dataset.loaded) {
                await showLots(host, row.dataset.sku, lots.querySelector('td'));
                lots.dataset.loaded = '1';
            }
            return;
        }

        const save = event.target.closest('.save-suggested');
        if (save) {
            const sku = save.closest('.lots-row').dataset.sku;
            const value = save.closest('td').querySelector('.suggested').value;
            if (value === '' || Number(value) < 0) {
                notify('Indica un precio sugerido de cero o más.', 'error');
                return;
            }
            const done = setBusy(save, '…');
            try {
                await BillingService.updateProduct(sku, { suggested_price: Number(value) });
                notify('Precio sugerido guardado.', 'success');
                products = (await BillingService.listProducts()).items;
                render(host, host.querySelector('#filter').value);
            } catch (error) {
                notify(errorText(error, 'No se pudo guardar el precio sugerido.'), 'error');
            } finally {
                done();
            }
            return;
        }

        const button = event.target.closest('.reprice');
        if (!button) return;
        const lotRow = button.closest('tr');
        const sku = button.closest('.lots-row').dataset.sku;
        const price = Number(lotRow.querySelector('.price').value);
        if (!(price > 0)) {
            notify('El precio tiene que ser mayor que cero.', 'error');
            return;
        }
        const done = setBusy(button, '…');
        try {
            await BillingService.repriceLot(sku, lotRow.dataset.lot, price);
            notify('Precio actualizado.', 'success');
            products = (await BillingService.listProducts()).items;
            render(host, host.querySelector('#filter').value);
        } catch (error) {
            notify(errorText(error, 'No se pudo reprecio.'), 'error');
        } finally {
            done();
        }
    });
}
