/**
 * WMS — startup and navigation, in the frame every BearSoft product shares
 * (`common/js/frame.js`). One page with sections, like SmartBilling: the
 * plan stays loaded while the user moves between the facility and a
 * warehouse.
 */
import { clearSession, getEmail, getRole, isTokenExpired } from '../common/js/session/auth.js';
import { mountSessionChip } from '../common/js/session/countdown.js';
import { watchNewVersion } from '../common/js/session/newVersion.js';
import { applyBrand, rememberedBrand } from './brand.js';
import { LOGIN_PATH } from './config.js';
import { escapeHtml } from './ui.js';
import { WmsService, errorText } from './services/WmsService.js';
import { mountFacilities } from './pages/FacilitiesPage.js';
import { mountFacilityPlan } from './pages/FacilityPlanPage.js';
import { mountWarehouse } from './pages/WarehousePage.js';
import { mountIndicators } from './pages/IndicatorsPage.js';
import { mountInitialLoad } from './pages/InitialLoadPage.js';
import { mountHistory } from './pages/HistoryPage.js';
import { mountInbound } from './pages/InboundPage.js';
import { mountOutbound } from './pages/OutboundPage.js';
import { mountMovements } from './pages/MovementsPage.js';
import { mountCoding } from './pages/CodingPage.js';
import { mountCatalog } from './pages/CatalogPage.js';
import { mountIntegration } from './pages/IntegrationPage.js';
import { mountHome } from './pages/HomePage.js';
import { mountStockReport } from './pages/StockReportPage.js';
import { mountMovementsReport } from './pages/MovementsReportPage.js';
import { mountDirect } from './pages/DirectPage.js';
import { mountReplacements } from './pages/ReplacementsPage.js';

// The WMS opens on Inicio; building the layout and the operation are each one
// option of the menu, with their pages inside.
const MENU = [
    { group: '', items: [
        { id: 'home', label: 'Inicio', icon: 'home', mount: mountHome },
        { id: 'layout', label: 'Layout', icon: 'stock', children: [
            { id: 'facilities', label: 'Instalaciones', mount: mountFacilities },
            { id: 'plan', label: 'Plano de la instalación', mount: mountFacilityPlan },
            { id: 'warehouse', label: 'Layout del almacén', mount: mountWarehouse },
            { id: 'coding', label: 'Codificación', mount: mountCoding },
            { id: 'history', label: 'Historial del layout', mount: mountHistory }
        ] },
        { id: 'operation', label: 'Operación', icon: 'commerce', children: [
            { id: 'catalog', label: 'Catálogo', mount: mountCatalog },
            { id: 'integration', label: 'Integración VENDER', mount: mountIntegration },
            { id: 'inbound', label: 'Ingresos', mount: mountInbound },
            { id: 'initial-load', label: 'Carga inicial', mount: mountInitialLoad },
            { id: 'replacements', label: 'Reemplazos por confirmar', mount: mountReplacements },
            { id: 'outbound', label: 'Salidas', mount: mountOutbound },
            { id: 'direct', label: 'Documento sin conexión', mount: mountDirect },
            { id: 'movements', label: 'Movimientos', mount: mountMovements },
            { id: 'stock', label: 'Existencias', mount: mountStockReport },
            { id: 'report', label: 'Reporte de ingresos y salidas', mount: mountMovementsReport },
            { id: 'indicators', label: 'Indicadores', mount: mountIndicators }
        ] }
    ] }
];

const ROLE_LABELS = { ADMIN: 'Administrador', MANAGER: 'Gerente', SELLER: 'Operador', REQUESTER: 'Consulta' };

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
    if (!found.parent) return `<span class="sd-crumb is-current" aria-current="page">${escapeHtml(found.item.label)}</span>`;
    return `<span class="sd-crumb">${escapeHtml(found.parent)}</span>` +
        window.SD_ICONS.svg('chevronRight', 'sd-crumb-sep') +
        `<span class="sd-crumb is-current" aria-current="page">${escapeHtml(found.item.label)}</span>`;
}

let closeMenu = () => {};

/** Opens a section; a page leaving with unsaved changes may hold the user back. */
async function show(name) {
    const found = findSection(name) || findSection('home');
    const view = document.getElementById('view');
    if (view.wmsLeave && !view.wmsLeave()) {
        history.replaceState(null, '', `#${view.wmsSection}`);
        return;
    }
    document.getElementById('sdNav').innerHTML = menuMarkup(found.item.id);
    document.getElementById('sdCrumbs').innerHTML = crumbsMarkup(found);
    document.title = `${found.item.label} — WMS`;
    if (location.hash.slice(1) !== found.item.id) history.replaceState(null, '', `#${found.item.id}`);
    closeMenu();
    const container = document.createElement('div');
    view.replaceChildren(container);
    // Each page opens at its top, not where the previous one was left.
    window.scrollTo(0, 0);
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
        homeHref: '#home',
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
    mountSessionChip('sessionChip');
    watchNewVersion('WMS');
    // The frame was drawn with BearSoft's logo: the remembered look first, then the company's.
    applyBrand(rememberedBrand());
    // Without an answer the remembered look stays; nothing else depends on it.
    WmsService.me().then((caller) => caller.brand && applyBrand(caller.brand)).catch(() => {});
    window.addEventListener('hashchange', () => show(location.hash.slice(1)));
    // The WMS opens on Inicio; a reload keeps its page by the hash.
    await show(location.hash.slice(1) || 'home');
};

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();
