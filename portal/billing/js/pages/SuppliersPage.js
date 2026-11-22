/**
 * SuppliersPage — who the shop buys from and who makes its products.
 *
 * Every supplier is registered with its NIT before anything is bought from
 * it. Its type says what it is (laboratory, distributor, importer...) and
 * whether it manufactures: only a supplier of such a type can be the
 * laboratory of a product.
 */
import { BillingService, errorText } from '../services/BillingService.js';
import { escapeHtml, notify, setBusy, rowIcon } from '../ui.js';

let types = [];

function typesHtml() {
    return types.length ? `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Tipo</th><th>Fabrica</th><th>En uso</th><th></th></tr></thead>
        <tbody>${types.map((type) => `
            <tr data-type="${type.id}">
                <td>${escapeHtml(type.name)}</td>
                <td>${type.is_manufacturer ? 'Sí' : 'No'}</td>
                <td>${type.is_active ? 'Sí' : 'No'}</td>
                <td><button type="button" class="btn-icon toggle-type"
                        data-tip="${type.is_active ? 'Desactivar' : 'Activar'}"
                        aria-label="${type.is_active ? 'Desactivar' : 'Activar'}">${
                        rowIcon(type.is_active ? 'close' : 'check')}</button></td>
            </tr>`).join('')}</tbody>
    </table></div>` : '<p class="muted small">Todavía no hay tipos de proveedor.</p>';
}

function suppliersHtml(suppliers) {
    const typeName = (id) => types.find((type) => type.id === id)?.name || '—';
    return suppliers.length ? `<div class="table-wrapper"><table class="data-table">
        <thead><tr><th>Proveedor</th><th>NIT</th><th>Tipo</th><th>Contacto</th>
                   <th class="numeric">Días de crédito</th><th>En uso</th><th></th></tr></thead>
        <tbody>${suppliers.map((supplier) => `
            <tr data-supplier="${supplier.id}" class="${supplier.is_active ? '' : 'muted'}">
                <td>${escapeHtml(supplier.name)}</td>
                <td>${escapeHtml(supplier.document)}</td>
                <td>${escapeHtml(typeName(supplier.supplier_type_id))}</td>
                <td>${escapeHtml(supplier.contact_name || '')}
                    <span class="muted">${escapeHtml(supplier.phone || '')}</span></td>
                <td class="numeric">${supplier.credit_days}</td>
                <td>${supplier.is_active ? 'Sí' : 'No'}</td>
                <td><button type="button" class="btn-icon toggle-supplier"
                        data-active="${supplier.is_active}"
                        data-tip="${supplier.is_active ? 'Desactivar' : 'Activar'}"
                        aria-label="${supplier.is_active ? 'Desactivar' : 'Activar'}">${
                        rowIcon(supplier.is_active ? 'close' : 'check')}</button></td>
            </tr>`).join('')}</tbody>
    </table></div>` : '<p class="muted small">Todavía no hay proveedores registrados.</p>';
}

async function paint(host) {
    let suppliers;
    [types, suppliers] = await Promise.all([
        BillingService.listSupplierTypes().then((page) => page.items),
        BillingService.listSuppliers().then((page) => page.items)
    ]);
    host.querySelector('#types').innerHTML = typesHtml();
    host.querySelector('#suppliers').innerHTML = suppliersHtml(suppliers);
    host.querySelector('#supplier-type').innerHTML = types.filter((type) => type.is_active)
        .map((type) => `<option value="${type.id}">${escapeHtml(type.name)}</option>`).join('');
}

/**
 * Paints the suppliers and their types, and wires them.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountSuppliers(host) {
    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Proveedores</h1>
            <p class="muted">Todo proveedor se registra con su NIT antes de comprarle. El
               laboratorio de un producto es un proveedor de un tipo que fabrica.</p>
        </div></header>
        <section class="card">
            <h3>Proveedor nuevo</h3>
            <div class="field-row">
                <label class="field" style="flex: 2 1 240px"><span>Nombre o razón social</span>
                    <input type="text" id="supplier-name" maxlength="200"></label>
                <label class="field"><span>NIT</span>
                    <input type="text" id="supplier-document" maxlength="40"></label>
                <label class="field"><span>Tipo</span><select id="supplier-type"></select></label>
            </div>
            <div class="field-row">
                <label class="field"><span>Contacto</span>
                    <input type="text" id="supplier-contact" maxlength="200"></label>
                <label class="field"><span>Teléfono</span>
                    <input type="text" id="supplier-phone" maxlength="40"></label>
                <label class="field"><span>Correo</span>
                    <input type="email" id="supplier-email" maxlength="254"></label>
                <label class="field"><span>Días de crédito</span>
                    <input type="number" id="supplier-credit" min="0" value="0"></label>
            </div>
            <button class="btn btn-save" id="add-supplier" data-btn-icon="check">Registrar proveedor</button>
        </section>
        <section class="card">
            <h3>Proveedores</h3>
            <div id="suppliers"><p class="muted small">Cargando…</p></div>
        </section>
        <section class="card">
            <h3>Tipos de proveedor</h3>
            <div id="types"></div>
            <div class="field-row">
                <label class="field"><span>Tipo nuevo</span>
                    <input type="text" id="type-name" maxlength="80" placeholder="Laboratorio"></label>
                <label class="field"><span>Fabrica productos</span>
                    <select id="type-manufacturer">
                        <option value="false">No</option>
                        <option value="true">Sí — puede ser el laboratorio de un producto</option>
                    </select></label>
            </div>
            <button class="btn btn-primary" id="add-type" data-btn-icon="plus">Agregar tipo</button>
        </section>`;
    await paint(host);

    const run = async (call, success) => {
        try {
            await call();
            notify(success, 'success');
            await paint(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo guardar.'), 'error');
        }
    };
    host.querySelector('#add-supplier').addEventListener('click', async (event) => {
        const text = (id) => host.querySelector(`#${id}`).value.trim() || null;
        if (!text('supplier-name') || !text('supplier-document') || !text('supplier-type')) {
            notify('Nombre, NIT y tipo son obligatorios.', 'error');
            return;
        }
        const done = setBusy(event.currentTarget, 'Registrando…');
        await run(() => BillingService.createSupplier({
            supplier_type_id: Number(text('supplier-type')),
            name: text('supplier-name'), document: text('supplier-document'),
            contact_name: text('supplier-contact'), phone: text('supplier-phone'),
            email: text('supplier-email'),
            credit_days: Number(host.querySelector('#supplier-credit').value) || 0
        }), 'Proveedor registrado.');
        done();
    });
    host.querySelector('#add-type').addEventListener('click', () => {
        const name = host.querySelector('#type-name').value.trim();
        if (!name) {
            notify('Escribe el nombre del tipo.', 'error');
            return;
        }
        run(() => BillingService.createSupplierType({
            name, is_manufacturer: host.querySelector('#type-manufacturer').value === 'true'
        }), 'Tipo agregado.');
    });
    host.querySelector('#types').addEventListener('click', (event) => {
        const row = event.target.closest('tr[data-type]');
        if (!row || !event.target.closest('.toggle-type')) return;
        const type = types.find((one) => one.id === Number(row.dataset.type));
        run(() => BillingService.updateSupplierType(type.id, { is_active: !type.is_active }),
            'Tipo actualizado.');
    });
    host.querySelector('#suppliers').addEventListener('click', (event) => {
        const button = event.target.closest('.toggle-supplier');
        if (!button) return;
        const id = button.closest('tr').dataset.supplier;
        run(() => BillingService.updateSupplier(id, { is_active: button.dataset.active !== 'true' }),
            'Proveedor actualizado.');
    });
}
