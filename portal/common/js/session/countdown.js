/**
 * Session countdown for the ES-module portals (SmartBilling, WMS), the same
 * line SmartDecisions shows in the account menu: the session ends with the
 * token, and seeing the time left keeps it from ending by surprise. The
 * frame (`common/js/frame.js`) already draws the empty line; this fills it
 * every minute and warns once, ten minutes before it ends.
 */
import { getPayload } from './auth.js';

const WARNING_MINUTES = 10;
const REFRESH_MS = 60000;

/** When the token ends, or null when it says nothing (never read as expired). */
function sessionExpiry() {
    const exp = getPayload()?.exp;
    return exp ? new Date(Number(exp) * 1000) : null;
}

function render(chip, state) {
    const expiry = sessionExpiry();
    if (!expiry) {
        chip.hidden = true;
        return;
    }
    const minutes = Math.floor((expiry.getTime() - Date.now()) / 60000);
    chip.hidden = false;
    chip.classList.toggle('warning', minutes <= WARNING_MINUTES);
    if (minutes <= 0) {
        chip.textContent = '⏱ Sesión expirada — vuelve a entrar';
        return;
    }
    chip.textContent = minutes >= 60
        ? `⏱ Sesión: ${Math.floor(minutes / 60)} h ${minutes % 60} min`
        : `⏱ Sesión: ${minutes} min`;
    if (minutes <= WARNING_MINUTES && !state.warned) {
        state.warned = true;
        window.SD_UI?.toast?.(`Tu sesión expira en ${minutes} min. ${state.keepsWork}`.trim(), 'info', 9000);
    }
}

/**
 * Starts the countdown on the frame's session line.
 *
 * @param {string} chipId - Element id of the line.
 * @param {string} [keepsWork] - What survives the expiry, said in the warning.
 */
export function mountSessionChip(chipId, keepsWork = '') {
    const chip = document.getElementById(chipId);
    if (!chip) return;
    const state = { warned: false, keepsWork };
    render(chip, state);
    setInterval(() => render(chip, state), REFRESH_MS);
}
