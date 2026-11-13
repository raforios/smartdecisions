/**
 * WmsService — every call the portal makes to the WMS service, in one place.
 *
 * The backend answers with data and stable codes; the wording of every code
 * lives here, so no screen shows a SCREAMING_SNAKE to the person drawing.
 */
import { resolveBases, request } from '../../common/js/session/apiClient.js';
import { getToken } from '../../common/js/session/auth.js';
import { WMS_URL, WMS_URL_LOCAL } from '../config.js';

const BASES = resolveBases({ remote: WMS_URL, local: WMS_URL_LOCAL });
const ROOT = '/v1/wms';

/** What each code the service can answer means for the person reading it. */
export const ERRORS = {
    FACILITY_NOT_FOUND: 'Esa instalación no existe.',
    FACILITY_CODE_EXISTS: 'Ese código ya lo usa otra instalación.',
    WAREHOUSE_NOT_FOUND: 'Ese almacén no existe o ya se quitó.',
    TOO_FEW_VERTICES: 'Hacen falta al menos tres vértices.',
    OUTLINE_CROSSES_ITSELF: 'Los lados se cruzan: mueve o vuelve a marcar los vértices.',
    OUTLINE_WITHOUT_SURFACE: 'Los vértices no encierran una superficie.',
    WAREHOUSE_OUTSIDE_SITE: 'Un almacén quedaría fuera del terreno de la instalación.',
    WAREHOUSES_OVERLAP: 'El almacén pisa a otro: pueden compartir una pared, no el piso.',
    ELEMENT_TYPE_NOT_FOUND: 'Ese tipo de elemento no existe.',
    ELEMENT_TYPE_EXISTS: 'Ya hay un tipo de elemento con ese código o esa letra.',
    AISLE_NUMBER_REPEATED: 'Dos pasillos tienen el mismo número.',
    AISLE_NOT_IN_LAYOUT: 'Un elemento apunta a un pasillo que no está en el almacén.',
    LOCATION_CODE_REPEATED: 'Dos elementos quedarían con el mismo código.',
    LAYOUT_OUTSIDE_WAREHOUSE: 'Un pasillo o un elemento queda fuera de las paredes del almacén.',
    ELEMENTS_OVERLAP: 'Dos elementos, o un elemento y un pasillo, ocupan el mismo lugar.',
    LEVELS_WITHOUT_TYPE_LEVELS: 'Ese tipo de elemento no tiene niveles.',
    WAREHOUSE_HAS_LAYOUT: 'Ese almacén tiene pasillos o elementos: vacíalo antes de quitarlo.',
    ROLE_NOT_ALLOWED: 'Tu rol no permite esta acción.'
};

/** The sentence for an error, or the fallback when the code is unknown. */
export function errorText(error, fallback) {
    if (error?.status === 403) return ERRORS.ROLE_NOT_ALLOWED;
    return ERRORS[error?.code] || fallback;
}

async function call(path, options = {}) {
    const headers = Object.assign(
        { Accept: 'application/json' },
        options.body ? { 'Content-Type': 'application/json' } : {},
        options.headers || {}
    );
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;

    const response = await request(BASES, `${ROOT}${path}`, { ...options, headers });

    let payload = null;
    if ((response.headers.get('content-type') || '').includes('application/json')) {
        try { payload = await response.json(); } catch (_) { /* empty body */ }
    }
    if (!response.ok) {
        const detail = payload?.detail;
        const error = new Error(`Error ${response.status} en el servicio.`);
        error.status = response.status;
        if (typeof detail === 'string' && /^[A-Z][A-Z0-9_]+$/.test(detail)) error.code = detail;
        throw error;
    }
    return payload;
}

const send = (method, body) => ({ method, body: JSON.stringify(body) });

export const WmsService = {
    listFacilities: () => call('/facilities'),
    createFacility: (body) => call('/facilities', send('POST', body)),
    updateFacility: (id, body) => call(`/facilities/${id}`, send('PUT', body)),

    listWarehouses: (facilityId) => call(`/facilities/${facilityId}/warehouses`),
    createWarehouse: (facilityId, body) => call(`/facilities/${facilityId}/warehouses`, send('POST', body)),
    updateWarehouse: (id, body) => call(`/warehouses/${id}`, send('PUT', body)),
    removeWarehouse: (id) => call(`/warehouses/${id}`, { method: 'DELETE' }),

    layoutVersions: (facilityId) => call(`/facilities/${facilityId}/layout-versions`),

    elementTypes: () => call('/element-types'),
    createElementType: (body) => call('/element-types', send('POST', body)),
    warehouseLayout: (warehouseId) => call(`/warehouses/${warehouseId}/layout`),
    saveWarehouseLayout: (warehouseId, body) => call(`/warehouses/${warehouseId}/layout`, send('PUT', body)),
    warehouseLayoutVersions: (warehouseId) => call(`/warehouses/${warehouseId}/layout-versions`)
};
