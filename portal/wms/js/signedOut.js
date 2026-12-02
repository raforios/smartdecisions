/**
 * The sign-in page says why the last session was closed by the service: a
 * company with its own portal entered by another address.
 */
import { SIGNED_OUT_KEY } from './config.js';
import { ERRORS } from './services/WmsService.js';

function show() {
    let reason = null;
    try {
        reason = sessionStorage.getItem(SIGNED_OUT_KEY);
        sessionStorage.removeItem(SIGNED_OUT_KEY);
    } catch (_) {
        return;
    }
    const note = document.getElementById('loginNote');
    if (!reason || !note) return;
    note.classList.add('error');
    note.textContent = ERRORS[reason] || reason;
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', show);
else show();
