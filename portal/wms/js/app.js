/**
 * WMS — startup and navigation, in the frame every BearSoft product shares
 * (`common/js/frame.js`). One page with sections, like SmartBilling: the
 * plan stays loaded while the user moves between the facility and a
 * warehouse.
 */
import { clearSession, getEmail, getRole, isTokenExpired } from '../common/js/session/auth.js';
import { LOGIN_PATH } from './config.js';
import { escapeHtml } from './ui.js';
import { errorText } from './services/WmsService.js';
import { mountFacilities } from './pages/FacilitiesPage.js';
import { mountFacilityPlan } from './pages/FacilityPlanPage.js';
import { mountWarehouse } from './pages/WarehousePage.js';
import { mountHistory } from './pages/HistoryPage.js';
import { mountInbound } from './pages/InboundPage.js';
import { mountOutbound } from './pages/OutboundPage.js';
import { mountMovements } from './pages/MovementsPage.js';
import { mountCoding } from './pages/CodingPage.js';
import { mountCatalog } from './pages/CatalogPage.js';

// Building the layout is one option of the menu, with its pages inside
// (Rafael, 16-nov-2026); the operation stays at the top.
const MENU = [
    { group: '', items: [
        { id: 'layout', label: 'Layout', icon: 'stock', children: [
            { id: 'facilities', label: 'Instalaciones', mount: mountFacilities },
            { id: 'plan', label: 'Plano de la instalación', mount: mountFacilityPlan },
            { id: 'warehouse', label: 'Layout del almacén', mount: mountWarehouse },
            { id: 'coding', label: 'Codificación', mount: mountCoding },
            { id: 'history', label: 'Historial del layout', mount: mountHistory }
        ] }
    ] },
    { group: 'Operación', items: [
        { id: 'catalog', label: 'Catálogo', icon: 'purchases', mount: mountCatalog },
        { id: 'inbound', label: 'Ingresos', icon: 'download', mount: mountInbound },
        { id: 'outbound', label: 'Salidas', icon: 'upload', mount: mountOutbound },
        { id: 'movements', label: 'Movimientos', icon: 'refresh', mount: mountMovements }
    ] }
];

const ROLE_LABELS = { ADMIN: 'Administrador', MANAGER: 'Gerente', SELLER: 'Operador', REQUESTER: 'Consulta' };
const LAST_SECTION_KEY = 'wms_section';

/** Every page with what holds it: the option it hangs from, or its group. */
const findSection = (id) => MENU.flatMap((section) => section.items.flatMap((item) => (item.children
    ? item.children.map((child) => ({ parent: item.label, item: child }))
    : [{ parent: section.group, item }]))).find(({ item }) => item.id === id);

function itemMarkup(item, current) {
    const icon = window.SD_ICONS.svg;
    const link = (one, cls) => {
        const active = one.id === current;
        return `<a class="${cls}${active ? ' is-active' : ''}" href="#${one.id}"` +
            `${active ? ' aria-current="page"' : ''}>${one.icon ? icon(one.icon) : ''}<span>${escapeHtml(one.label)}</span></a>`;
    };
    if (!item.children) return link(item, 'sd-item');
    // The option opens on its first page and stays open while one of its pages shows.
    const open = item.children.some((child) => child.id === current);
    return `<a class="sd-item${open ? ' is-open' : ''}" href="#${item.children[0].id}">${icon(item.icon)}` +
        `<span>${escapeHtml(item.label)}</span>${icon(open ? 'chevronDown' : 'chevronRight', 'sd-caret')}</a>` +
        (open ? `<div class="sd-subitems">${item.children.map((child) => link(child, 'sd-subitem')).join('')}</div>` : '');
}

function menuMarkup(current) {
    return MENU.map((section) => `<div class="sd-section">${section.group
        ? `<p class="sd-group">${escapeHtml(section.group)}</p>` : ''}${
        section.items.map((item) => itemMarkup(item, current)).join('')}</div>`).join('');
}

function crumbsMarkup(found) {
    return `<span class="sd-crumb">${escapeHtml(found.parent)}</span>` +
        window.SD_ICONS.svg('chevronRight', 'sd-crumb-sep') +
        `<span class="sd-crumb is-current" aria-current="page">${escapeHtml(found.item.label)}</span>`;
}

let closeMenu = () => {};

/** Opens a section; a page leaving with unsaved changes may hold the user back. */
async function show(name) {
    const found = findSection(name) || findSection('facilities');
    const view = document.getElementById('view');
    if (view.wmsLeave && !view.wmsLeave()) {
        history.replaceState(null, '', `#${view.wmsSection}`);
        return;
    }
    document.getElementById('sdNav').innerHTML = menuMarkup(found.item.id);
    document.getElementById('sdCrumbs').innerHTML = crumbsMarkup(found);
    document.title = `${found.item.label} — WMS`;
    sessionStorage.setItem(LAST_SECTION_KEY, found.item.id);
    if (location.hash.slice(1) !== found.item.id) history.replaceState(null, '', `#${found.item.id}`);
    closeMenu();
    const container = document.createElement('div');
    view.replaceChildren(container);
    view.wmsLeave = null;
    view.wmsSection = found.item.id;
    try {
        await found.item.mount(container, { go: (section) => { location.hash = section; }, view });
    } catch (error) {
        // The service did not answer (or refused): the page says so instead of
        // staying on «Cargando…». The console keeps the cause for whoever
        // looks into it.
        console.error(error);
        // An expired session answers 401: back to sign in, not «the service did not answer».
        if (error.status === 401) {
            logout();
            return;
        }
        container.innerHTML = `<div class="card"><p>${escapeHtml(errorText(error,
            'El servicio del WMS no respondió. Intenta de nuevo en unos segundos.'))}</p></div>`;
    }
}

function logout() {
    clearSession();
    window.location.replace(LOGIN_PATH);
}

const start = async () => {
    if (isTokenExpired() || !getEmail()) {
        logout();
        return;
    }
    const frame = window.SD_FRAME.mount({
        homeHref: '#facilities',
        logoSrc: 'assets/bear-face.jpg',
        brandHtml: '<b>WMS</b>',
        navHtml: menuMarkup(null),
        crumbsHtml: '',
        email: getEmail(),
        roleLabel: ROLE_LABELS[getRole()] || '',
        footerLogoSrc: 'assets/bearsoft-logo.png'
    });
    closeMenu = frame.closeMenu;
    frame.topbar.querySelector('#logoutButton').addEventListener('click', logout);
    window.addEventListener('hashchange', () => show(location.hash.slice(1)));
    await show(location.hash.slice(1) || sessionStorage.getItem(LAST_SECTION_KEY) || 'facilities');
};

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();
