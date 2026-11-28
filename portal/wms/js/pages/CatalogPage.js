/**
 * Catálogo: what VENDER describes: its products, each of a supplier with
 * its unit and its package, against which every receipt and order is
 * checked; its suppliers; and its warehouses, each with the warehouse of
 * the layout matched to it. VENDER sends them by API; the catalog is also
 * loaded from the template (Spanish headers, one row per product, always
 * whole), uploaded through FILES. What cannot be taken is listed with its
 * row and its reason. Each product keeps its codes: barcodes, QRs or the
 * client's own, by unit or by package, read in the warehouse's walk;
 * VENDER's barcode is one of them and changes only in VENDER's catalog.
 */
import { WmsService, errorText, reasonText } from '../services/WmsService.js';
import { escapeHtml, icon, productMarkup, notify } from '../ui.js';

const TEMPLATE = 'plantillas/plantilla_catalogo.xlsx';
const PRESENTATIONS = { UNIT: 'Unidad', PACKAGE: 'Paquete' };
const KINDS = { BARCODE: 'Código de barras', QR: 'QR', CLIENT: 'Código propio' };
const options = (labels) => Object.entries(labels).map(([id, label]) => `<option value="${id}">${label}</option>`).join('');

/** Length × width × height in cm, and the weight in kg. */
const measures = (one, kind) => `${one[`length_cm_${kind}`]} × ${one[`width_cm_${kind}`]} × ${one[`height_cm_${kind}`]} cm
    · ${one[`weight_kg_${kind}`]} kg`;

function productsMarkup(products) {
    if (!products.length) {
        return '<p class="muted">Todavía no hay productos: VENDER envía su catálogo, o descarga la plantilla, llénala y súbela.</p>';
    }
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Id</th><th>Producto</th><th>Proveedor</th><th class="numeric">Factor</th><th>Unidad</th>
                <th>Paquete</th><th>Mín. – máx. (u.)</th><th>Código de barras</th><th>Estado</th><th>Códigos</th></tr></thead>
            <tbody>${products.map((one) => `
                <tr>
                    <td>${one.vender_id}</td>
                    <td>${productMarkup(one)}</td>
                    <td>${escapeHtml(one.supplier_name)} <span class="muted small">${escapeHtml(one.supplier_code)}</span></td>
                    <td class="numeric">${one.factor}</td>
                    <td>${measures(one, 'uni')}</td>
                    <td>${one.factor > 1 ? measures(one, 'pack') : '<span class="muted">por unidad</span>'}</td>
                    <td>${one.stock_min_uni ?? '—'} – ${one.stock_max_uni ?? '—'}</td>
                    <td>${escapeHtml(one.barcode || '—')}</td>
                    <td><span class="badge ${one.active ? 'badge-info' : 'badge-muted'}">${one.active ? 'Activo' : 'De baja'}</span></td>
                    <td><button type="button" class="btn-icon" data-codes="${one.product_id}" data-tip="Ver y agregar sus códigos"
                        aria-label="Códigos de ${escapeHtml(one.sku)}">${icon('edit')}</button></td>
                </tr>`).join('')}
            </tbody>
        </table></div>`;
}

function suppliersMarkup(suppliers) {
    if (!suppliers.length) return '<p class="muted">VENDER todavía no envió sus proveedores.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Id</th><th>Código</th><th>Nombre</th></tr></thead>
            <tbody>${suppliers.map((one) => `<tr><td>${one.vender_id}</td>
                <td><span class="code">${escapeHtml(one.code)}</span></td><td>${escapeHtml(one.name)}</td></tr>`).join('')}
            </tbody>
        </table></div>`;
}

function warehousesMarkup(warehouses) {
    if (!warehouses.length) return '<p class="muted">VENDER todavía no envió sus almacenes.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Id</th><th>Código</th><th>Descripción</th><th>Venta</th><th>Almacén asociado</th></tr></thead>
            <tbody>${warehouses.map((one) => `<tr><td>${one.vender_id}</td>
                <td><span class="code">${escapeHtml(one.code)}</span></td><td>${escapeHtml(one.description)}</td>
                <td>${one.sale ? 'Sí' : '<span class="badge badge-warn">No</span>'}</td>
                <td>${one.warehouse_code ? `<span class="code">${escapeHtml(one.warehouse_code)}</span>`
                    : '<span class="muted">Sin asociar</span>'}</td></tr>`).join('')}
            </tbody>
        </table></div>`;
}

function resultMarkup(result) {
    const rows = result.rejected.map((one) => `
        <tr><td>${one.line_number}</td><td><span class="code">${escapeHtml(one.code || '—')}</span></td>
            <td>${escapeHtml(reasonText(one.reason))}</td></tr>`).join('');
    return `
        <p><strong>${result.created}</strong> nuevos · <strong>${result.updated}</strong> actualizados ·
           <strong>${result.withdrawn}</strong> dados de baja · <strong>${result.rejected.length}</strong> apartados</p>
        ${rows ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Fila</th><th>SKU</th><th>Motivo</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}`;
}

/** A product's codes, each with what it stands for and how it is written. */
function codesMarkup(product, codes) {
    return `
        <h3>Códigos de ${escapeHtml(product.sku)} <span class="muted small">${escapeHtml(product.name || '')}</span></h3>
        <p class="muted small">El recorrido del almacén lee estos códigos para saber qué producto es. El código de barras
           de VENDER se cambia sólo en el catálogo de VENDER.</p>
        ${codes.items.length ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Código</th><th>Es de</th><th>Tipo</th><th></th></tr></thead>
            <tbody>${codes.items.map((one) => `<tr><td class="nowrap"><span class="code">${escapeHtml(one.code)}</span></td>
                <td>${PRESENTATIONS[one.presentation]}</td><td>${KINDS[one.kind]}${one.from_vender ? ' · de VENDER' : ''}</td>
                <td>${one.code_id ? `<button type="button" class="btn-icon" data-remove="${one.code_id}" data-tip="Quitar el código"
                    aria-label="Quitar ${escapeHtml(one.code)}">${icon('trash')}</button>` : ''}</td></tr>`).join('')}
            </tbody></table></div>` : '<p class="muted">Todavía no tiene códigos.</p>'}
        <form id="codeForm" class="field-row" novalidate>
            <label class="field"><span>Código</span><input name="code" maxlength="60" required></label>
            <label class="field"><span>Es de</span><select name="presentation">${options(PRESENTATIONS)}</select></label>
            <label class="field"><span>Tipo</span><select name="kind">${options(KINDS)}</select></label>
            <button type="submit" class="btn btn-save" data-btn-icon="plus">Agregar</button>
        </form>
        <div class="form-actions"><button type="button" class="btn btn-ghost" data-btn-icon="close" id="closeCodes">Cerrar</button></div>`;
}

/** Opens a product's codes, to add one or take one out. */
async function showCodes(dialog, product) {
    let codes;
    try {
        codes = await WmsService.productCodes(product.product_id);
    } catch (error) {
        notify(errorText(error, 'No se pudieron leer los códigos.'), 'error');
        return;
    }
    dialog.innerHTML = codesMarkup(product, codes);
    if (!dialog.open) dialog.showModal();
    dialog.querySelector('#closeCodes').addEventListener('click', () => dialog.close());
    const taken = (error) => (error?.code === 'CODE_TAKEN' ? 'Ese código ya lo tiene otro producto.' : null);
    const form = dialog.querySelector('#codeForm');
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        try {
            await WmsService.addProductCode(product.product_id, { code: form.elements.code.value.trim(),
                presentation: form.elements.presentation.value, kind: form.elements.kind.value });
        } catch (error) {
            notify(taken(error) || errorText(error, 'No se pudo agregar el código.'), 'error');
            return;
        }
        notify('Código agregado.', 'success');
        showCodes(dialog, product);
    });
    dialog.querySelectorAll('[data-remove]').forEach((button) => button.addEventListener('click', async () => {
        try {
            await WmsService.removeProductCode(button.dataset.remove);
        } catch (error) {
            notify(errorText(error, 'No se pudo quitar el código.'), 'error');
            return;
        }
        notify('Código quitado.', 'success');
        showCodes(dialog, product);
    }));
}

export async function mountCatalog(host, { go, view }) {
    const [products, suppliers, warehouses] = await Promise.all([
        WmsService.listProducts(), WmsService.listSuppliers(), WmsService.listVenderWarehouses()
    ].map((call) => call.then((answer) => answer.items)));
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Catálogo de productos</h1>
            <p>Cada ingreso y cada salida se comprueba contra el catálogo. VENDER lo envía por el API, siempre completo:
               lo que ya no trae queda dado de baja. También se carga con la plantilla, una fila por producto.</p>
        </div></header>
        <section class="card">
            <h3>Cargar desde Excel</h3>
            <form id="catalogForm" class="panel-form" novalidate>
                <label class="field"><span>Archivo (.xlsx)</span>
                    <input type="file" name="file" accept=".xlsx" required></label>
                <div class="form-actions">
                    <a class="btn btn-secondary" data-btn-icon="download" href="${TEMPLATE}" download>Descargar plantilla</a>
                    <button type="submit" class="btn btn-primary" data-btn-icon="upload">Subir catálogo</button>
                </div>
            </form>
            <div id="catalogResult"></div>
        </section>
        <section class="card">
            <h3>Productos (${products.length})</h3>
            ${productsMarkup(products)}
        </section>
        <section class="card">
            <h3>Proveedores de VENDER (${suppliers.length})</h3>
            ${suppliersMarkup(suppliers)}
        </section>
        <section class="card">
            <h3>Almacenes de VENDER (${warehouses.length})</h3>
            <p class="muted small">Cada almacén del layout se asocia a uno de estos en «Plano de la instalación».</p>
            ${warehousesMarkup(warehouses)}
        </section>
        <dialog class="home-dialog" id="codesDialog"></dialog>`;

    const dialog = host.querySelector('#codesDialog');
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    host.querySelectorAll('[data-codes]').forEach((button) => button.addEventListener('click', () =>
        showCodes(dialog, products.find((one) => String(one.product_id) === button.dataset.codes))));

    const form = host.querySelector('#catalogForm');
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const button = form.querySelector('button[type=submit]');
        const done = window.SD_UI.setButtonBusy(button, 'Subiendo…');
        let result;
        try {
            const fileKey = await WmsService.uploadFile(form.elements.file.files[0]);
            result = await WmsService.loadCatalogFile({ file_key: fileKey });
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el catálogo no se cargó.'), 'error');
            return;
        } finally {
            done();
        }
        notify(`Catálogo cargado: ${result.created} nuevos, ${result.updated} actualizados, ${result.withdrawn} de baja.`,
               result.rejected.length ? 'info' : 'success');
        await mountCatalog(host, { go, view });
        host.querySelector('#catalogResult').innerHTML = resultMarkup(result);
    });
}
