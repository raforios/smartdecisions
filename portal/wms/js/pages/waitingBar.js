/**
 * What waits for a warehouse: receipts not placed yet (the warehouse was not
 * in use, or had no room) and orders not taken out yet. Once the warehouse
 * is in use, one click runs it all, the oldest first: receipts, then orders.
 * The same bar shows on Ingresos and Salidas.
 */
import { WmsService, errorText } from '../services/WmsService.js';
import { notify } from '../ui.js';

/** The bar, or nothing when nothing waits. */
export function waitingBar(warehouse, text) {
    if (!text) return '';
    return `<div class="waiting-bar">
        <p>${text} ${warehouse.in_use ? 'Se ejecuta cuando el almacén tiene lugar: si agregaste elementos, ejecútalo.'
            : 'El almacén todavía no está en uso: ponlo en uso en su instalación y ejecútalo aquí.'}</p>
        ${warehouse.in_use ? `<button type="button" class="btn btn-primary btn-small" data-btn-icon="play"
            id="runWaiting">Ejecutar lo que espera</button>` : ''}
    </div>`;
}

/** The click: runs what waits and says what ran. */
export function wireWaiting(host, warehouse, reload) {
    host.querySelector('#runWaiting')?.addEventListener('click', async (event) => {
        // Locked until the page is read again: a second click would run it twice.
        const done = window.SD_UI.setButtonBusy(event.currentTarget, 'Ejecutando…');
        let ran;
        try {
            ran = await WmsService.runWaiting(warehouse.id);
        } catch (error) {
            notify(errorText(error, 'El servicio no respondió: no se ejecutó nada.'), 'error');
            done();
            return;
        }
        notify(`Ejecutado: ${ran.receipts} ingreso(s) ubicados y ${ran.orders} salida(s) retiradas`
            + (ran.waiting_room ? `; ${ran.waiting_room} ingreso(s) siguen esperando espacio.` : '.'),
               ran.waiting_room ? 'info' : 'success');
        await reload();
    });
}
