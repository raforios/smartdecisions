/**
 * Documento sin conexión: a receipt or an order the warehouse registers in
 * the WMS when VENDER cannot be reached, with the same fields VENDER sends
 * and without its Id. It runs like one of VENDER's (placed or taken out at
 * once) and waits, listed below, until VENDER records it on its side and
 * confirms it with the Id it gave it.
 */
import { WmsService, errorText, reasonText } from '../services/WmsService.js';
import { escapeHtml, icon, notify, stamp } from '../ui.js';

const KINDS = { RECEIPT: 'Ingreso', ORDER: 'Salida' };
const STATUSES = {
    RECEIVED: 'quedó esperando a que su almacén esté en uso',
    IN_PROGRESS: 'se ejecutó en parte y espera el resto',
    COMPLETED: 'se ejecutó entero',
    SHORT: 'se cerró con faltante',
    REJECTED: 'no entró'
};

const today = () => new Date().toLocaleDateString('en-CA');
const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

function lineMarkup(products, receipt) {
    return `
        <tr class="direct-line">
            <td><select name="sku" required><option value="">Elige un producto</option>${products.map((one) => `
                <option value="${escapeHtml(one.sku)}">${escapeHtml(one.sku)} · ${escapeHtml(one.name || '')}</option>`).join('')}</select></td>
            <td><input type="number" name="packages" min="0" step="any" value="0"></td>
            <td><input type="number" name="units" min="0" step="any" value="0"></td>
            <td><input type="text" name="lot" maxlength="60"></td>
            ${receipt ? '<td><input type="date" name="expiry"></td>' : ''}
            <td><button type="button" class="btn-icon remove" data-tip="Quitar la línea" aria-label="Quitar la línea">${icon('trash')}</button></td>
        </tr>`;
}

function pendingMarkup(items) {
    if (!items.length) return '<p class="muted">VENDER ya confirmó todos los documentos hechos en el WMS.</p>';
    return `
        <div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Registrado</th><th>Tipo</th><th>N.º WMS</th><th>Fecha</th><th>Proveedor</th><th>Almacén VENDER</th>
                <th>Líneas</th><th>Registrado por</th></tr></thead>
            <tbody>${items.map((one) => `
                <tr><td>${stamp(one.registered_at)}</td><td>${KINDS[one.kind]}</td><td>${one.document_id}</td>
                    <td>${escapeHtml(one.document_date)}</td><td>${escapeHtml(one.supplier)}</td><td>${escapeHtml(one.warehouse_code)}</td>
                    <td>${one.lines.map((line) => `<span class="code">${escapeHtml(line.sku)}</span> ${number(line.packages)} paq. + ${number(line.units)} u.`).join('<br>')}</td>
                    <td>${escapeHtml(one.registered_by || '—')}</td></tr>`).join('')}
            </tbody></table></div>`;
}

/** What the form sends: VENDER's fields, without its Id. */
function bodyOf(form, receipt) {
    const value = (name) => form.elements[name]?.value.trim() || null;
    const items = [...form.querySelectorAll('.direct-line')].map((row) => ({
        sku: row.querySelector('[name=sku]').value,
        packages: Number(row.querySelector('[name=packages]').value) || 0,
        units: Number(row.querySelector('[name=units]').value) || 0,
        lot: row.querySelector('[name=lot]').value.trim() || null,
        ...(receipt ? { expiry_date: row.querySelector('[name=expiry]').value || null } : {})
    }));
    const body = { document_date: value('date'), supplier: value('supplier'), warehouse_code: value('warehouse'),
                   description: value('description'), items };
    if (receipt) return body;
    const customer = { code: value('customerCode'), name: value('customerName') };
    return { ...body, delivery_date: value('delivery'), customer: customer.code || customer.name ? customer : null,
             route_code: value('route'), truck_code: value('truck') };
}

function resultText(kind, answer) {
    const id = answer.request_id || answer.order_id;
    if (!id) return `${KINDS[kind]} rechazado: ${reasonText(answer.reason)}.`;
    const parts = [`${KINDS[kind]} N.º ${id} registrado; ${STATUSES[answer.status] || answer.status}.`];
    if (answer.lines_rejected.length) {
        parts.push(`Apartadas: ${answer.lines_rejected.map((line) => `línea ${line.line_number} (${reasonText(line.reason)})`).join(', ')}.`);
    }
    return parts.join(' ');
}

export async function mountDirect(host) {
    const [suppliers, warehouses, products] = await Promise.all([
        WmsService.listSuppliers(), WmsService.listVenderWarehouses(), WmsService.listProducts()]);
    const active = products.items.filter((one) => one.active);
    let kind = 'RECEIPT';

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Documento sin conexión</h1>
            <p>Cuando no hay conexión con VENDER, registra aquí el ingreso o la salida con los mismos datos que enviaría VENDER.
               El WMS lo ejecuta igual que uno de VENDER y lo deja pendiente hasta que VENDER lo registra de su lado y lo
               confirma; cuando después VENDER lo envíe, no se registra dos veces.</p>
        </div></header>
        <section class="card">
            <form id="directForm" class="panel-form" novalidate>
                <div class="form-actions">
                    ${Object.entries(KINDS).map(([id, label]) => `<button type="button" class="btn ${id === kind ? 'btn-primary' : 'btn-ghost'}"
                        data-kind="${id}" aria-pressed="${id === kind}">${label}</button>`).join('')}
                </div>
                <div class="field-row">
                    <label class="field"><span>Fecha del documento</span><input type="date" name="date" value="${today()}" required></label>
                    <label class="field"><span>Proveedor</span><select name="supplier" required>
                        <option value="">Elige el proveedor</option>${suppliers.items.map((one) => `<option value="${escapeHtml(one.code)}">
                            ${escapeHtml(one.code)} · ${escapeHtml(one.name)}</option>`).join('')}</select></label>
                    <label class="field"><span>Almacén de VENDER</span><select name="warehouse" required>
                        <option value="">Elige el almacén</option>${warehouses.items.map((one) => `<option value="${escapeHtml(one.code)}">
                            ${escapeHtml(one.code)} · ${escapeHtml(one.description)}</option>`).join('')}</select></label>
                </div>
                <div class="field-row" id="orderFields" hidden>
                    <label class="field"><span>Fecha de entrega</span><input type="date" name="delivery"></label>
                    <label class="field"><span>Código del cliente</span><input type="text" name="customerCode" maxlength="40"></label>
                    <label class="field"><span>Nombre del cliente</span><input type="text" name="customerName" maxlength="120"></label>
                    <label class="field"><span>Ruta</span><input type="text" name="route" maxlength="40"></label>
                    <label class="field"><span>Camión</span><input type="text" name="truck" maxlength="40"></label>
                </div>
                <label class="field"><span>Descripción</span><input type="text" name="description" maxlength="500"
                    placeholder="Por qué se registró sin VENDER"></label>
                <div id="directLines"></div>
                <div class="form-actions">
                    <button type="button" class="btn btn-secondary" data-btn-icon="plus" id="addLine">Agregar línea</button>
                    <button type="submit" class="btn btn-save" data-btn-icon="check">Registrar</button>
                </div>
            </form>
        </section>
        <section class="card">
            <h2>Pendientes de confirmar por VENDER</h2>
            <div id="pendingRows"><p class="muted">Cargando…</p></div>
        </section>`;

    const form = host.querySelector('#directForm');
    const linesHost = host.querySelector('#directLines');
    const supplierPick = form.elements.supplier;
    // A document is of one supplier: its lines offer only that supplier's products.
    const offered = () => active.filter((one) => !supplierPick.value || one.supplier_code === supplierPick.value);
    const linesTable = () => {
        const receipt = kind === 'RECEIPT';
        linesHost.innerHTML = `
            <div class="table-wrapper"><table class="data-table" data-no-pager>
                <thead><tr><th>Producto</th><th>Paquetes</th><th>Unidades</th><th>Lote</th>${receipt ? '<th>Vencimiento</th>' : ''}<th></th></tr></thead>
                <tbody>${lineMarkup(offered(), receipt)}</tbody>
            </table></div>`;
    };
    const showPending = async () => {
        const target = host.querySelector('#pendingRows');
        try {
            target.innerHTML = pendingMarkup((await WmsService.directPending()).items);
        } catch (error) {
            target.innerHTML = `<p class="muted">${escapeHtml(errorText(error, 'No se pudieron leer los pendientes.'))}</p>`;
        }
    };

    host.querySelectorAll('[data-kind]').forEach((button) => button.addEventListener('click', () => {
        kind = button.dataset.kind;
        host.querySelectorAll('[data-kind]').forEach((one) => {
            const on = one === button;
            one.setAttribute('aria-pressed', String(on));
            one.classList.toggle('btn-primary', on);
            one.classList.toggle('btn-ghost', !on);
        });
        host.querySelector('#orderFields').hidden = kind !== 'ORDER';
        linesTable();
    }));
    supplierPick.addEventListener('change', linesTable);
    host.querySelector('#addLine').addEventListener('click', () => {
        linesHost.querySelector('tbody').insertAdjacentHTML('beforeend', lineMarkup(offered(), kind === 'RECEIPT'));
    });
    linesHost.addEventListener('click', (event) => {
        const remove = event.target.closest('.remove');
        if (remove && linesHost.querySelectorAll('.direct-line').length > 1) remove.closest('tr').remove();
    });
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const receipt = kind === 'RECEIPT';
        const body = bodyOf(form, receipt);
        if (!body.supplier || !body.warehouse_code || !body.document_date) {
            notify('Elige la fecha, el proveedor y el almacén.', 'error');
            return;
        }
        if (body.items.some((line) => !line.sku || line.units + line.packages <= 0)) {
            notify('Cada línea necesita su producto y una cantidad.', 'error');
            return;
        }
        try {
            const answer = await (receipt ? WmsService.directReceipt(body) : WmsService.directOrder(body));
            notify(resultText(kind, answer), answer.request_id || answer.order_id ? 'success' : 'error');
            if (answer.request_id || answer.order_id) {
                form.elements.description.value = '';
                linesTable();
                await showPending();
            }
        } catch (error) {
            notify(errorText(error, 'No se pudo registrar el documento.'), 'error');
        }
    });

    linesTable();
    await showPending();
}
