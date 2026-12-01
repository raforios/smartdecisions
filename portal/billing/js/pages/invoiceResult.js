/**
 * The invoice of a sale, or a credit note, on its way to the SIN. The service answers the sale
 * at once with its invoice PENDING and sends it to the SIN right after
 * (the SIN can take longer than a request may wait): the page asks again
 * until the SIN answered, and only then says how it ended and prints.
 */
import { BillingService } from '../services/BillingService.js';
import { money } from '../ui.js';

// About a minute: the SIN has been taking 32 s to receive an invoice.
const WAIT_MS = 2000;
const TRIES = 30;

const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/**
 * The sale once its invoice left PENDING, or as it stands after a minute.
 *
 * @param {object} sale The sale as the service answered it.
 * @returns {Promise<object>} The sale, read again.
 */
export async function settledSale(sale) {
    let current = sale;
    for (let tries = 0; tries < TRIES && current.invoice?.state === 'PENDING'; tries += 1) {
        await pause(WAIT_MS);
        try {
            current = await BillingService.getSale(sale.sale_id);
        } catch (error) {
            // A failed reading is not the SIN's answer: the next one may come.
            console.warn('Sale not read while waiting for the SIN:', error);
        }
    }
    return current;
}

/**
 * Sends by hand an invoice that stayed PENDING, and waits for the SIN.
 * The request may be cut before the SIN answers; the service finishes it
 * anyway, so the page keeps asking.
 *
 * @param {string} saleId The sale.
 * @returns {Promise<object>} The sale, read again.
 */
export async function sendPending(saleId) {
    try {
        return await settledSale(await BillingService.submitInvoice(saleId));
    } catch (error) {
        console.warn('Sending cut before the SIN answered; still waiting:', error);
        return settledSale(await BillingService.getSale(saleId));
    }
}

/**
 * What the cashier reads of a sale, and whether its ticket prints: an
 * invoice the SIN refused or that is still on its way is not a valid
 * document yet.
 *
 * @param {object} sale The sale, settled.
 * @returns {{text: string, variant: string, printable: boolean}}
 */
export function invoiceOutcome(sale) {
    const invoice = sale.invoice;
    if (!invoice) {
        return { text: `Nota ${sale.number} emitida por Bs ${money(sale.total)}.`,
                 variant: 'success', printable: true };
    }
    switch (invoice.state) {
    case 'REJECTED':
        return { text: `El SIN rechazó la factura ${invoice.number}`
                     + `${invoice.rejections?.length ? `: ${invoice.rejections[0]}` : ''}. `
                     + 'La venta quedó registrada: corrige los datos y emítela de nuevo en Ventas.',
                 variant: 'error', printable: false };
    case 'PENDING':
        return { text: `La factura ${invoice.number} sigue enviándose al SIN. `
                     + 'Imprímela desde Ventas cuando la acepte.',
                 variant: 'info', printable: false };
    case 'OFFLINE':
        return { text: `Factura ${invoice.number} emitida fuera de línea por Bs ${money(sale.total)}.`,
                 variant: 'success', printable: true };
    default:
        return { text: `Factura ${invoice.number} emitida por Bs ${money(sale.total)}.`,
                 variant: 'success', printable: true };
    }
}

/**
 * A credit note once it left PENDING, or as it stands after a minute.
 *
 * @param {object} note The note as the service answered it.
 * @returns {Promise<object>} The note, read again.
 */
export async function settledNote(note) {
    let current = note;
    for (let tries = 0; tries < TRIES && current.state === 'PENDING'; tries += 1) {
        await pause(WAIT_MS);
        try {
            current = (await BillingService.listReturns(note.sale_id)).items
                .find((one) => one.credit_note_id === note.credit_note_id) || current;
        } catch (error) {
            console.warn('Note not read while waiting for the SIN:', error);
        }
    }
    return current;
}

/**
 * Sends by hand a note that stayed PENDING, or issues again one the SIN
 * refused (the queue then sends it), and waits for the SIN. A request cut
 * before the answer is finished by the service anyway, so the page keeps
 * asking.
 *
 * @param {object} note The note.
 * @param {Function} request The call: submitReturn or reissueReturn.
 * @returns {Promise<object>} The note, read again.
 */
export async function sendNote(note, request) {
    try {
        return await settledNote(await request(note.sale_id, note.credit_note_id));
    } catch (error) {
        console.warn('Sending cut before the SIN answered; still waiting:', error);
        return settledNote({ ...note, state: 'PENDING' });
    }
}

/**
 * What the manager reads of a return, and whether its note prints: a note
 * the SIN refused or that is still on its way is not a valid document yet.
 * The return itself stands in every case.
 *
 * @param {object} note The note, settled.
 * @returns {{text: string, variant: string, printable: boolean}}
 */
export function noteOutcome(note) {
    switch (note.state) {
    case 'REJECTED':
        return { text: `El SIN rechazó la nota de crédito-débito ${note.number}`
                     + `${note.rejections?.length ? `: ${note.rejections[0]}` : ''}. La devolución `
                     + 'quedó registrada: emite la nota de nuevo desde la lista.',
                 variant: 'error', printable: false };
    case 'PENDING':
        return { text: `La devolución quedó registrada; la nota ${note.number} sigue enviándose `
                     + 'al SIN. Imprímela desde la lista cuando la acepte.',
                 variant: 'info', printable: false };
    default:
        return { text: `Nota de crédito-débito ${note.number} aceptada por el SIN.`,
                 variant: 'success', printable: true };
    }
}
