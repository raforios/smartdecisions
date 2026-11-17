/**
 * Catálogo: the client's products, against which every receipt and order is
 * checked (Rafael, 16-nov-2026). VENDER sends it by API; here it is loaded
 * from the template (Spanish headers, one row per presentation), uploaded
 * through FILES. What cannot be taken is listed with its row and its reason.
 */
import { WmsService, errorText, reasonText } from '../services/WmsService.js';
import { escapeHtml, notify } from '../ui.js';

const TEMPLATE = 'plantillas/plantilla_catalogo.xlsx';
const today = () => new Date().toISOString().slice(0, 10);

function productsMarkup(products) {
    if (!products.length) {
        return '<p class="muted">Todavía no hay productos: descarga la plantilla, llénala y súbela.</p>';
    }
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Código</th><th>Descripción</th><th>Presentaciones</th><th>Lote</th>
                <th>Vencimiento</th><th>Estado</th></tr></thead>
            <tbody>${products.map((one) => `
                <tr>
                    <td><span class="code">${escapeHtml(one.sku)}</span></td>
                    <td>${escapeHtml(one.description)}${one.brand ? ` <span class="muted small">· ${escapeHtml(one.brand)}</span>` : ''}</td>
                    <td>${one.presentations.map((unit) => `${escapeHtml(unit.unit)} × ${unit.factor}`).join(', ')}</td>
                    <td>${one.tracks_lot ? 'Sí' : 'No'}</td>
                    <td>${one.tracks_expiry ? 'Sí' : 'No'}</td>
                    <td><span class="badge ${one.active ? 'badge-info' : 'badge-muted'}">${one.active ? 'Activo' : 'De baja'}</span></td>
                </tr>`).join('')}
            </tbody>
        </table></div>`;
}

function resultMarkup(result) {
    const rows = result.rejected.map((one) => `
        <tr><td>${one.line_number}</td><td><span class="code">${escapeHtml(one.sku || '—')}</span></td>
            <td>${escapeHtml(reasonText(one.reason))}</td></tr>`).join('');
    return `
        <p><strong>${result.created}</strong> nuevos · <strong>${result.updated}</strong> corregidos ·
           <strong>${result.withdrawn}</strong> dados de baja · <strong>${result.rejected.length}</strong> apartados</p>
        ${rows ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Fila</th><th>Código</th><th>Motivo</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}`;
}

export async function mountCatalog(host, { go, view }) {
    const { items: products } = await WmsService.listProducts();
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Catálogo de productos</h1>
            <p>Cada ingreso y cada salida se comprueba contra el catálogo. VENDER lo envía por el API; también se
               carga con la plantilla: una fila por presentación, y una baja es una fila con el código y «No» en «Activo».</p>
        </div></header>
        <section class="card">
            <h3>Cargar desde Excel</h3>
            <form id="catalogForm" class="panel-form" novalidate>
                <div class="field-row">
                    <label class="field"><span>Archivo (.xlsx)</span>
                        <input type="file" name="file" accept=".xlsx" required></label>
                    <label class="field"><span>Fecha del catálogo</span>
                        <input type="date" name="document_date" value="${today()}" required></label>
                </div>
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
        </section>`;

    const form = host.querySelector('#catalogForm');
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!form.reportValidity()) return;
        const button = form.querySelector('button[type=submit]');
        const done = window.SD_UI.setButtonBusy(button, 'Subiendo…');
        let result;
        try {
            const fileKey = await WmsService.uploadFile(form.elements.file.files[0]);
            result = await WmsService.loadCatalogFile({ file_key: fileKey, document_date: form.elements.document_date.value });
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: el catálogo no se cargó.'), 'error');
            return;
        } finally {
            done();
        }
        notify(`Catálogo cargado: ${result.created} nuevos, ${result.updated} corregidos, ${result.withdrawn} de baja.`,
               result.rejected.length ? 'info' : 'success');
        await mountCatalog(host, { go, view });
        host.querySelector('#catalogResult').innerHTML = resultMarkup(result);
    });
}
