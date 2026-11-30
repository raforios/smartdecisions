/**
 * Corrects what the walk of an initial load registered by mistake: for a
 * product and lot, the locations where the walk registered it, how much
 * each still has registered and holds now, and how many units to take back
 * from one. What is taken back is to place again; the kárdex keeps both
 * the registration and its correction.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { escapeHtml, notify } from '../ui.js';

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 3 });

/** Per location, what the walk registered of a product and lot, less what was taken back. */
function registeredBy(movements, line) {
    const same = (one) => one.sku === line.sku && (one.lot || null) === (line.lot || null);
    const per = new Map();
    // The kárdex comes newest first: a correction only counts after what it corrects.
    movements.filter(same).sort((a, b) => a.movement_id - b.movement_id).forEach((one) => {
        if (one.kind === 'FOUND' && one.to_code) per.set(one.to_code, (per.get(one.to_code) || 0) + one.quantity);
        if (one.kind === 'ADJUST' && one.from_code && per.has(one.from_code)) {
            per.set(one.from_code, per.get(one.from_code) - one.quantity);
        }
    });
    return [...per.entries()].filter(([, quantity]) => quantity > 0.0005).sort(([a], [b]) => a.localeCompare(b));
}

function markup(line, rows, held) {
    const title = `${escapeHtml(line.sku)}${line.lot ? ` · lote ${escapeHtml(line.lot)}` : ' · sin lote'}`;
    return `<h2>Corregir lo registrado</h2>
        <p><strong>${title}</strong>${line.name ? ` — ${escapeHtml(line.name)}` : ''}</p>
        <p class="muted">Quita lo que el recorrido registró por error en una ubicación: esas unidades vuelven a quedar por
           ubicar. No se puede quitar más de lo registrado ahí ni de lo que la ubicación tiene ahora.</p>
        ${rows.length ? `<div class="table-wrapper"><table class="data-table" data-no-pager>
            <thead><tr><th>Ubicación</th><th>Registrado (u.)</th><th>Tiene ahora (u.)</th><th>Quitar (u.)</th></tr></thead>
            <tbody>${rows.map(([code, quantity]) => {
                const spot = held.get(code);
                const top = Math.min(quantity, spot?.quantity || 0);
                return `<tr><td class="nowrap">${escapeHtml(code)}</td><td class="num">${number(quantity)}</td>
                    <td class="num">${number(spot?.quantity || 0)}</td>
                    <td><div class="take-back">
                        <input type="number" min="0" step="any" max="${top}" value="${top}" data-units="${escapeHtml(code)}"
                            aria-label="Unidades a quitar de ${escapeHtml(code)}" ${top > 0 ? '' : 'disabled'}>
                        <button type="button" class="btn btn-delete" data-btn-icon="undo" data-take="${escapeHtml(code)}"
                            ${top > 0 ? '' : 'disabled'}>Quitar</button></div></td></tr>`;
            }).join('')}</tbody></table></div>`
            : '<p class="muted">El recorrido no tiene nada registrado de este producto y lote que se pueda quitar.</p>'}
        <div class="form-actions"><button type="button" class="btn btn-ghost" data-btn-icon="close" id="closeTakeBack">Cerrar</button></div>`;
}

/**
 * Opens the correction of a product and lot of the initial load.
 *
 * @param {HTMLDialogElement} dialog - Where it is shown.
 * @param {string|number} warehouseId - The warehouse walked.
 * @param {object} line - The product and lot, as the initial load lists it.
 * @param {Function} onDone - After something was taken back.
 */
export async function openTakeBack(dialog, warehouseId, line, onDone) {
    let movements;
    let stock;
    try {
        [{ items: movements }, { locations: stock }] = await Promise.all([
            WmsService.movements(warehouseId), WmsService.warehouseStock(warehouseId)]);
    } catch (error) {
        notify(errorText(error, 'No se pudo leer lo registrado.'), 'error');
        return;
    }
    const held = new Map(stock.map((spot) => [spot.code, {
        label: spot.label_id,
        quantity: spot.items.filter((item) => item.sku === line.sku && (item.lot || null) === (line.lot || null))
            .reduce((sum, item) => sum + item.quantity, 0)
    }]));
    dialog.innerHTML = markup(line, registeredBy(movements, line), held);
    if (!dialog.open) dialog.showModal();
    dialog.querySelector('#closeTakeBack').addEventListener('click', () => dialog.close());
    dialog.querySelectorAll('[data-take]').forEach((button) => button.addEventListener('click', async () => {
        const code = button.dataset.take;
        const field = dialog.querySelector(`[data-units="${CSS.escape(code)}"]`);
        const units = Number(field.value);
        if (!(units > 0) || units > Number(field.max)) {
            notify(`Escribe entre 0 y ${number(field.max)} u.`, 'error');
            return;
        }
        const done = window.SD_UI.setButtonBusy(button, 'Quitando…');
        try {
            await WmsService.takeBackFound({ label_id: held.get(code).label, sku: line.sku, lot: line.lot || null,
                                             units, packages: 0 });
        } catch (error) {
            done();
            notify(errorText(error, 'No se pudo corregir.'), 'error');
            return;
        }
        notify(`Corregido: ${number(units)} u. menos en ${code}; vuelven a quedar por ubicar.`, 'success');
        dialog.close();
        onDone();
    }));
}
