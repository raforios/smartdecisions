/**
 * SettingsPage — the merchant's data, how it numbers its documents, how it
 * invoices and whether it takes exchanges and returns.
 *
 * It is the first screen of a new installation: without the shop the note has
 * nobody to belong to, and the backend answers SHOP_NOT_FOUND. What it shows
 * is saved in three places: the shop, its invoicing settings and the branch
 * it sells from (address, phone and municipality go on the ticket).
 */
import {
    BillingService, RETURN_WINDOWS, errorText, workingPoint
} from '../services/BillingService.js';
import { escapeHtml, notify, rowIcon, setBusy } from '../ui.js';

const WIDTHS = [['MM_80', '80 mm'], ['MM_58', '58 mm']];

/** The events this system issues offline: the first four of the SIN's catalogue. */
const OFFLINE_EVENTS = ['1', '2', '3', '4'];

async function paintContingency(host) {
    const state = host.querySelector('#contingency-state');
    try {
        const status = await BillingService.contingency();
        state.textContent = status.offline
            ? `Fuera de línea desde ${status.contingency.started_at.replace('T', ' ').slice(0, 16)}`
              + ` · ${status.contingency.pending_invoices} factura(s) esperan su envío.`
              + ' El sistema reintenta solo.'
            : 'En línea: cada factura se envía al SIN en el momento.';
        host.querySelector('#contingency-start').disabled = status.offline;
        host.querySelector('#contingency-recover').disabled = !status.offline;
    } catch (error) {
        state.textContent = errorText(error, 'No se pudo leer la conexión con el SIN.');
    }
}

// How long the page watches a recovery running in the background: sending
// the packages can take minutes; the status card stays true either way.
const RECOVERY_WAIT_MS = 5000;
const RECOVERY_TRIES = 36;

/**
 * Watches a recovery asked by hand while it runs in the background, and
 * says when the point of sale is online again.
 *
 * @param {HTMLElement} host Where the card paints.
 */
async function watchRecovery(host) {
    for (let tries = 0; tries < RECOVERY_TRIES; tries += 1) {
        await new Promise((resolve) => { setTimeout(resolve, RECOVERY_WAIT_MS); });
        try {
            if (!(await BillingService.contingency()).offline) {
                notify('Conexión recuperada: las facturas fuera de línea se enviaron al SIN.',
                       'success');
                return;
            }
        } catch (error) {
            // A failed reading is not the answer: the next one may come.
            console.warn('Contingency not read while recovering:', error);
        }
    }
    notify('El SIN todavía no responde; el sistema seguirá reintentando.', 'info');
}

async function wireContingency(host) {
    try {
        const { entries } = await BillingService.siatCatalog('SIGNIFICANT_EVENTS');
        host.querySelector('#contingency-event').innerHTML = entries
            .filter((entry) => OFFLINE_EVENTS.includes(entry.code))
            .map((entry) => `<option value="${escapeHtml(entry.code)}">${
                escapeHtml(entry.description)}</option>`).join('');
    } catch (error) {
        // Without the catalogue there is nothing to choose; the status still shows.
        if (error.code !== 'CATALOG_NOT_SYNCED') {
            notify(errorText(error, 'No se pudieron leer los eventos del SIN.'), 'error');
        }
    }
    host.querySelector('#contingency-start').addEventListener('click', async (event) => {
        const done = setBusy(event.currentTarget, 'Pasando…');
        try {
            await BillingService.startContingency(
                Number(host.querySelector('#contingency-event').value));
            notify('Las facturas se emiten fuera de línea desde ahora.', 'success');
        } catch (error) {
            notify(errorText(error, 'No se pudo pasar a fuera de línea.'), 'error');
        } finally {
            done();
            await paintContingency(host);
        }
    });
    host.querySelector('#contingency-recover').addEventListener('click', async (event) => {
        const done = setBusy(event.currentTarget, 'Reintentando…');
        try {
            const result = await BillingService.recoverContingency();
            if (result.queued) {
                notify('Reintentando en segundo plano: las facturas fuera de línea se envían al SIN '
                       + 'en paquetes. Puedes seguir trabajando.', 'info');
                await watchRecovery(host);
            } else {
                notify(result.recovered ? 'El punto de venta ya estaba en línea.'
                    : 'El SIN todavía no responde; el sistema seguirá reintentando.',
                result.recovered ? 'success' : 'info');
            }
        } catch (error) {
            notify(errorText(error, 'No se pudo reintentar.'), 'error');
        } finally {
            done();
            await paintContingency(host);
        }
    });
    await paintContingency(host);
}

/**
 * The shop's types of expense: each says whether its expenses carry the
 * invoice (utilities, supermarket) or a receipt or a reason (errands, transport).
 *
 * @param {HTMLElement} holder Where the card paints.
 */
async function mountExpenseTypes(holder) {
    const { items } = await BillingService.listExpenseCategories();
    holder.innerHTML = `
        <h3>Tipos de egreso</h3>
        <p class="muted small">Los gastos que el local hace para operar. Marca los que siempre
           traen factura; los demás piden número de recibo o una justificación.</p>
        ${items.length ? `<div class="table-wrapper"><table class="data-table">
            <thead><tr><th>Tipo</th><th>Exige factura</th><th>En uso</th><th></th></tr></thead>
            <tbody>${items.map((item) => `
                <tr data-id="${item.category_id}" data-name="${escapeHtml(item.name)}"
                    data-invoice="${item.requires_invoice}" data-active="${item.is_active}">
                    <td>${escapeHtml(item.name)}</td>
                    <td>${item.requires_invoice ? 'Sí' : 'No'}</td>
                    <td>${item.is_active ? 'Sí' : 'No'}</td>
                    <td>
                        <button type="button" class="btn-icon toggle-invoice" aria-label="Cambiar factura"
                                data-tip="${item.requires_invoice ? 'Ya no exige factura' : 'Exige factura'}">${
                                rowIcon('edit')}</button>
                        <button type="button" class="btn-icon toggle-active"
                                aria-label="${item.is_active ? 'Desactivar' : 'Activar'}"
                                data-tip="${item.is_active ? 'Desactivar' : 'Activar'}">${
                                rowIcon(item.is_active ? 'close' : 'check')}</button>
                    </td>
                </tr>`).join('')}</tbody>
        </table></div>` : '<p class="muted small">Todavía no hay tipos de egreso.</p>'}
        <div class="field-row">
            <label class="field"><span>Tipo nuevo</span>
                <input type="text" id="expense-type-name" maxlength="80"
                       placeholder="EGRESO - SERVICIOS"></label>
            <label class="field"><span>Exige factura</span>
                <select id="expense-type-invoice">
                    <option value="false">No — recibo o justificación</option>
                    <option value="true">Sí — siempre con factura</option>
                </select></label>
        </div>
        <button class="btn btn-primary" id="add-expense-type" data-btn-icon="plus">Agregar tipo</button>`;

    const save = async (id, body, success) => {
        try {
            await (id ? BillingService.updateExpenseCategory(id, body)
                      : BillingService.createExpenseCategory(body));
            notify(success, 'success');
            await mountExpenseTypes(holder);
        } catch (error) {
            notify(errorText(error, 'No se pudo guardar el tipo de egreso.'), 'error');
        }
    };
    holder.querySelector('#add-expense-type').addEventListener('click', () => {
        const name = holder.querySelector('#expense-type-name').value.trim();
        if (!name) {
            notify('Escribe el nombre del tipo de egreso.', 'error');
            return;
        }
        save(null, { name, requires_invoice:
            holder.querySelector('#expense-type-invoice').value === 'true' }, 'Tipo agregado.');
    });
    // Assigned, not added: the card repaints into the same holder.
    holder.onclick = (event) => {
        const row = event.target.closest('tr[data-id]');
        if (!row) return;
        const current = { name: row.dataset.name, requires_invoice: row.dataset.invoice === 'true',
                          is_active: row.dataset.active === 'true' };
        if (event.target.closest('.toggle-invoice')) {
            save(row.dataset.id, { ...current, requires_invoice: !current.requires_invoice },
                 'Tipo actualizado.');
        } else if (event.target.closest('.toggle-active')) {
            save(row.dataset.id, { ...current, is_active: !current.is_active }, 'Tipo actualizado.');
        }
    };
}

/**
 * Paints the settings and saves them.
 *
 * @param {HTMLElement} host Where the section mounts.
 */
export async function mountSettings(host) {
    let settings = null;
    try {
        settings = await BillingService.getSettings();
    } catch (error) {
        // A freshly installed shop has no settings yet: that is not a failure,
        // it is where it starts.
        if (error.code !== 'SHOP_NOT_FOUND') throw error;
    }

    const value = (field, fallback = '') => escapeHtml(settings?.[field] ?? fallback);

    host.innerHTML = `
        <header class="sd-page-head"><div>
            <h1>Configuración</h1>
            <p class="muted">Lo que se imprime en cada nota y cómo se numeran.</p>
        </div></header>

        <div class="sd-grid sd-grid-half">
            <section class="card">
                <h3>El comercio</h3>
                <label class="field">
                    <span>Nombre comercial</span>
                    <input type="text" id="trade_name" maxlength="200"
                           value="${value('trade_name')}" required>
                </label>
                <div class="field-row">
                    <label class="field">
                        <span>NIT</span>
                        <input type="text" id="document" maxlength="40" value="${value('document')}">
                    </label>
                    <label class="field">
                        <span>Teléfono</span>
                        <input type="text" id="phone" maxlength="40" value="${value('phone')}">
                    </label>
                </div>
                <label class="field">
                    <span>Dirección</span>
                    <input type="text" id="address" maxlength="300" value="${value('address')}">
                </label>
                <label class="field">
                    <span>Pie de la nota</span>
                    <input type="text" id="ticket_footer" maxlength="200"
                           placeholder="¡Gracias por su compra!"
                           value="${value('ticket_footer')}">
                </label>
            </section>

            <section class="card">
                <h3>Notas y mostrador</h3>
                <div class="field-row">
                    <label class="field">
                        <span>Serie de venta</span>
                        <input type="text" id="sale_series" maxlength="8"
                               value="${value('sale_series', 'A')}">
                    </label>
                    <label class="field">
                        <span>Serie de compra</span>
                        <input type="text" id="purchase_series" maxlength="8"
                               value="${value('purchase_series', 'C')}">
                    </label>
                </div>
                <div class="field-row">
                    <label class="field">
                        <span>Serie de órdenes de compra</span>
                        <input type="text" id="order_series" maxlength="8"
                               value="${value('order_series', 'OC')}">
                    </label>
                    <label class="field">
                        <span>Serie de boletas de egreso</span>
                        <input type="text" id="expense_series" maxlength="8"
                               value="${value('expense_series', 'E')}">
                    </label>
                </div>
                <label class="field">
                    <span>Ancho del papel</span>
                    <select id="ticket_width">
                        ${WIDTHS.map(([code, label]) => `
                            <option value="${code}"
                                ${settings?.ticket_width === code ? 'selected' : ''}>
                                ${label}
                            </option>`).join('')}
                    </select>
                </label>
                <label class="field">
                    <span>Descuentos por línea</span>
                    <select id="discounts_enabled">
                        <option value="false" ${settings?.discounts_enabled ? '' : 'selected'}>
                            Desactivados
                        </option>
                        <option value="true" ${settings?.discounts_enabled ? 'selected' : ''}>
                            Activados
                        </option>
                    </select>
                </label>
                <label class="field">
                    <span>Enviar a SmartDecisions</span>
                    <select id="send_to_smartdecisions">
                        <option value="false" ${settings?.send_to_smartdecisions ? '' : 'selected'}>
                            No
                        </option>
                        <option value="true" ${settings?.send_to_smartdecisions ? 'selected' : ''}>
                            Sí — cada venta y cada producto llegan a tu análisis comercial
                        </option>
                    </select>
                </label>

                ${settings ? `
                    <p class="muted small">
                        Próxima nota de venta: <strong>${settings.sale_series}-${
                            String(settings.next_sale_number).padStart(6, '0')}</strong> ·
                        próxima compra: <strong>${settings.purchase_series}-${
                            String(settings.next_purchase_number).padStart(6, '0')}</strong>.
                        La numeración no se reinicia al cambiar el nombre.
                    </p>` : `
                    <p class="muted small">
                        Todavía no guardaste la configuración: hasta hacerlo, el
                        mostrador no puede emitir notas.
                    </p>`}

            </section>

            <!-- Rules BearSoft sets for the SaaS: the shop only switches them
                 on and picks one of the windows offered. -->
            <section class="card">
                <h3>Cambios y devoluciones</h3>
                <label class="field">
                    <span>Cambios de productos</span>
                    <select id="exchanges_enabled">
                        <option value="false" ${settings?.exchanges_enabled ? '' : 'selected'}>
                            No se aceptan
                        </option>
                        <option value="true" ${settings?.exchanges_enabled ? 'selected' : ''}>
                            Se aceptan, por el mismo valor o más
                        </option>
                    </select>
                </label>
                <label class="field">
                    <span>Devoluciones</span>
                    <select id="returns_enabled">
                        <option value="false" ${settings?.returns_enabled ? '' : 'selected'}>
                            No se aceptan
                        </option>
                        <option value="true" ${settings?.returns_enabled ? 'selected' : ''}>
                            Se aceptan
                        </option>
                    </select>
                </label>
                <label class="field">
                    <span>Plazo desde la venta</span>
                    <select id="return_window_hours">
                        <option value="">Sin plazo elegido</option>
                        ${RETURN_WINDOWS.map((hours) => `
                            <option value="${hours}"
                                ${settings?.return_window_hours === hours ? 'selected' : ''}>
                                ${hours} horas
                            </option>`).join('')}
                    </select>
                </label>
                <p class="muted small">
                    El mismo plazo vale para cambios y devoluciones; pasado el plazo
                    no hay ni uno ni otro. Una venta a crédito no tiene cambios ni
                    devoluciones. Un producto fallado se cambia siempre, con un
                    ajuste de inventario por falla.
                </p>
            </section>

            <!-- Branch and point of sale go INSIDE the CUF, so they belong to
                 the pharmacy and not to the service. Nominativity is a flag
                 because a pharmacy that still issues internal notes has to
                 keep selling until it is authorized. -->
            <section class="card">
                <h3>Facturación electrónica</h3>
                <label class="field">
                    <span>Emitir factura en cada venta</span>
                    <select id="invoicing_enabled">
                        <option value="false" ${settings?.invoicing_enabled ? '' : 'selected'}>
                            No — nota de venta interna
                        </option>
                        <option value="true" ${settings?.invoicing_enabled ? 'selected' : ''}>
                            Sí — cada venta se envía al SIN como factura
                        </option>
                    </select>
                </label>
                <p class="muted small">
                    Al activarlo, toda venta pide el documento del comprador y su
                    tipo, y cada producto necesita sus códigos del SIN. Si el SIN
                    rechaza la factura o no responde, la venta no se registra.
                </p>
                <label class="field">
                    <span>Municipio</span>
                    <input type="text" id="municipality" maxlength="25"
                           placeholder="La Paz" value="${value('municipality')}">
                </label>
                <p class="muted small">
                    Sucursal y punto de venta forman parte del CUF de cada factura:
                    deben ser los que registraste en el SIN.
                </p>
                <div class="form-actions">
                    <button class="btn btn-secondary" id="sync-catalogs" data-btn-icon="refresh" type="button">
                        Sincronizar catálogos del SIN
                    </button>
                </div>
                <!-- Contingency: the system enters it alone when the SIN does not
                     answer, and leaves it alone; by hand only when the shop knows
                     first, like a point of sale with no internet. -->
                <h4>Conexión con el SIN</h4>
                <p class="muted small" id="contingency-state">Consultando…</p>
                <div class="field-row">
                    <label class="field">
                        <span>Motivo para emitir fuera de línea</span>
                        <select id="contingency-event"></select>
                    </label>
                </div>
                <div class="form-actions">
                    <button class="btn btn-secondary" id="contingency-start" data-btn-icon="flag" type="button">
                        Emitir fuera de línea
                    </button>
                    <button class="btn btn-secondary" id="contingency-recover" data-btn-icon="refresh" type="button">
                        Reintentar envío ahora
                    </button>
                </div>
                <p class="muted small">
                    Trae del SIN las leyendas, los tipos de documento, las unidades y
                    los productos de tu actividad. Hazlo antes de la primera factura
                    y cuando el SIN anuncie cambios.
                </p>
                <p class="muted small">
                    Se vende desde la sucursal <strong>${value('branch', 0)}</strong>,
                    punto de venta <strong>${value('point_of_sale', 0)}</strong>.
                </p>
                <label class="field">
                    <span>Hora de alerta de cierre de caja</span>
                    <input type="time" id="cash_alert_time"
                           value="${value('cash_alert_time').slice(0, 5)}">
                </label>
                <p class="muted small">
                    Desde esta hora, el sistema avisa qué cajas siguen abiertas. Cada
                    caja es de un día: la que quede abierta no deja vender al día
                    siguiente hasta cerrarla.
                </p>
                <label class="field">
                    <span>Exigir documento del comprador</span>
                    <select id="buyer_required">
                        <option value="false" ${settings?.buyer_required ? '' : 'selected'}>
                            No — se puede vender al mostrador
                        </option>
                        <option value="true" ${settings?.buyer_required ? 'selected' : ''}>
                            Sí — obligatorio en toda venta
                        </option>
                    </select>
                </label>
                <p class="muted small">
                    Al facturar electrónicamente es obligatorio: la norma exige el
                    <strong>número de documento</strong> en toda factura, sin importar
                    el monto. El nombre no es obligatorio.
                </p>

                <button class="btn btn-save btn-block" id="save" data-btn-icon="check">Guardar</button>
            </section>
        </div>
        <section class="card" id="expense-types" ${settings ? '' : 'hidden'}></section>`;

    wireContingency(host);
    if (settings) await mountExpenseTypes(host.querySelector('#expense-types'));

    host.querySelector('#sync-catalogs').addEventListener('click', async (event) => {
        const done = setBusy(event.currentTarget, 'Sincronizando…');
        try {
            const { catalogs } = await BillingService.syncSiatCatalogs();
            notify(`${catalogs.length} catálogos del SIN sincronizados.`, 'success');
        } catch (error) {
            notify(errorText(error, 'No se pudieron sincronizar los catálogos.'), 'error');
        } finally {
            done();
        }
    });

    host.querySelector('#save').addEventListener('click', async (event) => {
        const tradeName = host.querySelector('#trade_name').value.trim();
        if (!tradeName) {
            notify('El nombre comercial es obligatorio: se imprime en cada nota.', 'error');
            return;
        }
        const done = setBusy(event.currentTarget, 'Guardando…');
        const text = (id) => host.querySelector(`#${id}`).value.trim() || null;
        try {
            const flag = (id) => host.querySelector(`#${id}`).value === 'true';
            const hours = host.querySelector('#return_window_hours').value;
            // The shop first: the first time it creates the head office the
            // branch fields below belong to.
            await BillingService.saveShop({
                trade_name: tradeName,
                sale_series: host.querySelector('#sale_series').value.trim() || 'A',
                purchase_series: host.querySelector('#purchase_series').value.trim() || 'C',
                order_series: host.querySelector('#order_series').value.trim() || 'OC',
                expense_series: host.querySelector('#expense_series').value.trim() || 'E',
                discounts_enabled: flag('discounts_enabled'),
                send_to_smartdecisions: flag('send_to_smartdecisions'),
                cash_alert_time: host.querySelector('#cash_alert_time').value || null,
                returns_enabled: flag('returns_enabled'),
                exchanges_enabled: flag('exchanges_enabled'),
                return_window_hours: hours ? Number(hours) : null
            });
            const { branch } = workingPoint((await BillingService.listBranches()).items);
            if (branch) {
                await BillingService.updateBranch(branch.id, {
                    address: text('address'), phone: text('phone'),
                    municipality: text('municipality')
                });
            }
            const invoicing = await BillingService.getInvoicing();
            await BillingService.saveInvoicing({
                ...invoicing,
                nit: text('document'),
                ticket_footer: text('ticket_footer'),
                ticket_width: host.querySelector('#ticket_width').value,
                buyer_required: flag('buyer_required'),
                invoicing_enabled: flag('invoicing_enabled')
            });
            document.getElementById('shopName').textContent = tradeName;
            notify('Configuración guardada.', 'success');
            await mountSettings(host);
        } catch (error) {
            notify(errorText(error, 'No se pudo guardar.'), 'error');
        } finally {
            done();
        }
    });
}
