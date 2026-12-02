/**
 * WmsService — every call the portal makes to the WMS service, in one place.
 *
 * The backend answers with data and stable codes; the wording of every code
 * lives here, so no screen shows a SCREAMING_SNAKE to the person drawing.
 */
import { resolveBases, request } from '../../common/js/session/apiClient.js';
import { clearSession, getToken } from '../../common/js/session/auth.js';
import { FILES_BUCKET, FILES_URL, LOGIN_PATH, SIGNED_OUT_KEY, WMS_URL, WMS_URL_LOCAL } from '../config.js';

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
    OPENING_OFF_WALL: 'Una puerta o ventana se sale de su pared: con esas paredes o medidas ya no entra.',
    OPENINGS_OVERLAP: 'Dos puertas o ventanas ocupan el mismo tramo de una pared.',
    NOTHING_FITS: 'Con esas medidas no entra ningún pasillo con sus elementos: prueba con medidas más chicas o menos margen.',
    LEVELS_WITHOUT_TYPE_LEVELS: 'Ese tipo de elemento no tiene niveles.',
    WAREHOUSE_IN_USE: 'Ese almacén está en uso: ya no se elimina.',
    FACILITY_IN_USE: 'La instalación tiene un almacén en uso: ya no se elimina.',
    WAREHOUSE_CODE_EXISTS: 'Ese código ya lo tiene otro almacén de la instalación.',
    CODE_LOCKED: 'Con un almacén en uso las etiquetas ya están impresas: ese código ya no cambia.',
    WAREHOUSE_NOT_EMPTY: 'El almacén tiene productos: vacíalo antes.',
    DOMAIN_NOT_ALLOWED: 'Tu empresa entra por su propia dirección del WMS, no por ésta.',
    ELEMENT_HOLDS_STOCK: 'Un elemento que quitas tiene productos: el almacén está en uso, muévelos antes.',
    ELEMENT_HAS_HISTORY: 'Un elemento que quitas tiene movimientos en su historial: en un almacén en uso se queda.',
    NOTHING_TO_LABEL: 'No hay ubicaciones para esas etiquetas.',
    PRODUCT_NOT_IN_CATALOG: 'El producto no está en el catálogo.',
    WAREHOUSE_NOT_FOUND: 'VENDER no envió ese almacén.',
    WAREHOUSE_NOT_FOR_SALE: 'Ese almacén de VENDER no es de venta: de él no salen pedidos.',
    SUPPLIER_NOT_FOUND: 'Ese proveedor no está en la lista de proveedores de VENDER.',
    OTHER_SUPPLIER: 'El producto es de otro proveedor.',
    QUANTITY_REQUIRED: 'La línea no trae unidades ni paquetes.',
    EXPIRY_MISMATCH: 'El vencimiento no es el que ya tiene ese lote.',
    ID_REPEATED: 'El mismo Id vino dos veces en el envío.',
    CODE_REPEATED: 'El mismo código vino dos veces en el envío.',
    CODE_TAKEN: 'Ese código ya lo tiene otro Id de VENDER.',
    VENDER_WAREHOUSE_NOT_FOUND: 'Ese almacén de VENDER no existe.',
    VENDER_WAREHOUSE_TAKEN: 'Otro almacén ya está asociado a ese almacén de VENDER.',
    VENDER_WAREHOUSE_REQUIRED: 'Primero asocia el almacén con su almacén de VENDER: sin eso no recibiría ingresos ni salidas.',
    USER_IN_OTHER_FACILITY: 'Esa persona ya trabaja en otra instalación: quítala de allá primero.',
    MEMBER_NOT_FOUND: 'Esa persona no trabaja en la instalación.',
    DESIGN_NOT_ALLOWED: 'Sólo un gerente o el responsable de la instalación cambian su layout.',
    PRODUCT_DATA_INVALID: 'Un dato del producto no es válido o falta: el Id, el factor o una medida.',
    EMPTY_FILE: 'El archivo no tiene productos.',
    FILES_SERVICE_UNREACHABLE: 'El servicio de archivos no respondió.',
    FILES_SERVICE_REJECTED: 'El servicio de archivos no pudo leer el archivo.',
    FILES_SERVICE_NOT_CONFIGURED: 'El WMS todavía no está conectado al servicio de archivos.',
    DUPLICATE_REQUEST: 'Ya llegó ese documento con las mismas cantidades.',
    RESENT_WITH_DIFFERENCES: 'Salida reenviada con otras cantidades: no se aplica, queda como inconsistencia.',
    STOCK_ALREADY_TAKEN: 'Lo que queda del ingreso ya no alcanza: parte salió en una orden o se movió.',
    DOCUMENT_MISMATCH: 'Mismo Id con otro almacén, proveedor o producto: es otro documento.',
    CONFIRMATION_REQUIRED: 'Ingreso reenviado con otras cantidades: espera que el almacén lo confirme.',
    REPLACEMENT_REFUSED: 'El almacén rechazó el reemplazo del ingreso.',
    REPLACEMENT_NOT_FOUND: 'Ese reemplazo no existe.',
    ALREADY_DECIDED: 'Ese reemplazo ya se confirmó o se rechazó.',
    DATES_REVERSED: 'La fecha inicial va después de la final.',
    REQUEST_NOT_FOUND: 'Ese ingreso no existe.',
    LOCATION_NOT_FOUND: 'Esa ubicación no está en el almacén.',
    EXCEEDS_CAPACITY: 'No cabe tanto en esa ubicación.',
    ORDER_NOT_FOUND: 'Ese pedido no existe.',
    STOCK_RANGE_INVALID: 'El stock máximo es menor que el mínimo.',
    SAME_LOCATION: 'Es la misma ubicación.',
    STOCK_NOT_HERE: 'Esa ubicación no tiene tanto de ese producto.',
    MORE_THAN_FOUND: 'Es más de lo que el recorrido registró en esa ubicación.',
    SURPLUS_NOT_CONFIRMED: 'La cantidad pasa lo que falta ubicar y no se confirmó como diferencia.',
    VEHICLE_NOT_FOUND: 'Ese vehículo no existe o no es de esta instalación.',
    PRODUCT_NOT_FOUND: 'Ese producto no existe.',
    CODE_NOT_FOUND: 'Ese código ya no existe.',
    RANGES_OUT_OF_ORDER: 'Los días del rojo tienen que ser menos que los del verde.',
    ROLE_NOT_ALLOWED: 'Tu rol no permite esta acción.'
};

/** The sentence for an error, or the fallback when the code is unknown. */
export function errorText(error, fallback) {
    if (error?.status === 401) return 'Tu sesión venció: vuelve a iniciar sesión.';
    if (error?.status === 403) return ERRORS.ROLE_NOT_ALLOWED;
    return ERRORS[error?.code] || fallback;
}

/** Why a line or a product was set aside, in a few words and without the final stop. */
export function reasonText(code) {
    return (ERRORS[code] || 'No entró').replace(/\.$/, '');
}

async function ask(path, options = {}) {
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
        // A company with its own portal entered by another one: the session ends here.
        if (error.code === 'DOMAIN_NOT_ALLOWED') {
            clearSession();
            try { sessionStorage.setItem(SIGNED_OUT_KEY, error.code); } catch (_) { /* the page still leaves */ }
            window.location.replace(LOGIN_PATH);
        }
        throw error;
    }
    return payload;
}

// What changes only when someone edits the layout: the facilities, their
// warehouses, the kinds of element, the coding and a warehouse's plan. Every
// page reads them again, and each read is a round trip; kept for a few
// minutes, a page reads only what moves (stock, receipts, orders). Any change
// sent to the service forgets them all, so the user's own edits show at once;
// another user's, within those minutes at most.
const KEPT_READS = [/^\/facilities$/, /^\/facilities\/[^/]+\/warehouses$/, /^\/element-types$/, /^\/coding$/,
                    /^\/warehouses\/[^/]+\/layout$/];
const KEEP_MS = 3 * 60000;
const kept = new Map();

/** A call to the service; the reads above come from what was kept while it is fresh. */
function call(path, options = {}) {
    if ((options.method || 'GET').toUpperCase() !== 'GET') {
        kept.clear();
        return ask(path, options);
    }
    if (!KEPT_READS.some((pattern) => pattern.test(path))) return ask(path, options);
    const hit = kept.get(path);
    if (hit && Date.now() - hit.at < KEEP_MS) return hit.answer;
    // The promise is kept, so two parts of a page asking at once share one round trip.
    const answer = ask(path, options);
    kept.set(path, { at: Date.now(), answer });
    answer.catch(() => kept.delete(path));
    return answer;
}

const send = (method, body) => ({ method, body: JSON.stringify(body) });

const SHEET_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

/**
 * Uploads a file the WMS will read: FILES signs the PUT, the bytes go
 * straight to the bucket's root (a file read once and removed), and only its
 * key travels to the WMS.
 */
async function uploadFile(file) {
    const headers = { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
    const signed = await fetch(`${FILES_URL}/v1/s3/upload-presigned`, { method: 'POST', headers, body: JSON.stringify({
        bucket_name: FILES_BUCKET, file_path: '', validation: false, content_type: SHEET_TYPE,
        file_name: `${Date.now()}_${file.name.replace(/[^\w.-]+/g, '_')}` }) });
    if (!signed.ok) {
        const error = new Error(`Error ${signed.status} al firmar la subida.`);
        error.status = signed.status;
        error.code = 'FILES_SERVICE_REJECTED';
        throw error;
    }
    const { presigned_url: url, file_key: key } = await signed.json();
    const put = await fetch(url, { method: 'PUT', headers: { 'Content-Type': SHEET_TYPE }, body: file });
    if (!put.ok) {
        const error = new Error(`Error ${put.status} al subir el archivo.`);
        error.code = 'FILES_SERVICE_UNREACHABLE';
        throw error;
    }
    return key;
}

/** A short-lived address FILES signs to download a stored file, such as the labels' PDF. */
async function fileUrl(key) {
    const response = await fetch(`${FILES_URL}/v1/s3/download-url/${FILES_BUCKET}/${key}`,
                                 { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!response.ok) {
        const error = new Error(`Error ${response.status} al firmar la descarga.`);
        error.status = response.status;
        error.code = 'FILES_SERVICE_REJECTED';
        throw error;
    }
    return (await response.json()).url;
}

export const WmsService = {
    listFacilities: () => call('/facilities'),
    createFacility: (body) => call('/facilities', send('POST', body)),
    updateFacility: (id, body) => call(`/facilities/${id}`, send('PUT', body)),
    deleteFacility: (id) => call(`/facilities/${id}`, { method: 'DELETE' }),
    me: () => call('/me'),
    listMembers: (facilityId) => call(`/facilities/${facilityId}/members`),
    saveMember: (facilityId, body) => call(`/facilities/${facilityId}/members`, send('PUT', body)),
    removeMember: (facilityId, email) => call(`/facilities/${facilityId}/members/${encodeURIComponent(email)}`,
                                             { method: 'DELETE' }),
    listVehicles: (facilityId) => call(`/facilities/${facilityId}/vehicles`),
    createVehicle: (facilityId, body) => call(`/facilities/${facilityId}/vehicles`, send('POST', body)),
    updateVehicle: (vehicleId, body) => call(`/vehicles/${vehicleId}`, send('PUT', body)),
    removeVehicle: (vehicleId) => call(`/vehicles/${vehicleId}`, { method: 'DELETE' }),

    listWarehouses: (facilityId) => call(`/facilities/${facilityId}/warehouses`),
    createWarehouse: (facilityId, body) => call(`/facilities/${facilityId}/warehouses`, send('POST', body)),
    updateWarehouse: (id, body) => call(`/warehouses/${id}`, send('PUT', body)),
    removeWarehouse: (id) => call(`/warehouses/${id}`, { method: 'DELETE' }),
    setWarehouseStatus: (id, status) => call(`/warehouses/${id}/status`, send('PUT', { status })),
    matchVenderWarehouse: (id, body) => call(`/warehouses/${id}/vender-warehouse`, send('PUT', body)),

    layoutVersions: (facilityId) => call(`/facilities/${facilityId}/layout-versions`),

    elementTypes: () => call('/element-types'),
    createElementType: (body) => call('/element-types', send('POST', body)),
    changeElementType: (id, body) => call(`/element-types/${id}`, send('PUT', body)),
    coding: () => call('/coding'),
    saveCoding: (body) => call('/coding', send('PUT', body)),
    warehouseLayout: (warehouseId) => call(`/warehouses/${warehouseId}/layout`),
    saveWarehouseLayout: (warehouseId, body) => call(`/warehouses/${warehouseId}/layout`, send('PUT', body)),
    proposeLayout: (warehouseId, body) => call(`/warehouses/${warehouseId}/layout/proposal`, send('POST', body)),
    warehouseLayoutVersions: (warehouseId) => call(`/warehouses/${warehouseId}/layout-versions`),

    uploadFile,
    fileUrl,
    loadCatalogFile: (body) => call('/catalog/file', send('POST', body)),
    listProducts: () => call('/products'),
    listSuppliers: () => call('/suppliers'),
    listVenderWarehouses: () => call('/vender-warehouses'),
    listReplacements: (status = 'PENDING') => call(`/replacements?status=${encodeURIComponent(status)}`),
    applyReplacement: (id) => call(`/replacements/${id}/apply`, send('POST', {})),
    refuseReplacement: (id) => call(`/replacements/${id}/refuse`, send('POST', {})),
    directReceipt: (body) => call('/direct/inbound', send('POST', body)),
    directOrder: (body) => call('/direct/outbound', send('POST', body)),
    directPending: () => call('/direct/pending'),
    movementsReport: (dateFrom, dateTo, warehouseId) => call(`/reports/movements?${new URLSearchParams({
        date_from: dateFrom, date_to: dateTo, ...(warehouseId ? { warehouse_id: warehouseId } : {}) })}`),
    indicators: (dateFrom, dateTo, warehouseId) => call(`/reports/indicators?${new URLSearchParams({
        date_from: dateFrom, date_to: dateTo, ...(warehouseId ? { warehouse_id: warehouseId } : {}) })}`),
    listMessages: (day) => call(`/integration-messages?day=${encodeURIComponent(day)}`),
    listInbound: (warehouseId) => call(`/inbound?warehouse_id=${encodeURIComponent(warehouseId)}`),
    warehouseStock: (warehouseId) => call(`/warehouses/${warehouseId}/stock`),
    expiryRanges: () => call('/expiry-ranges'),
    saveExpiryRanges: (body) => call('/expiry-ranges', send('PUT', body)),
    productCodes: (productId) => call(`/products/${productId}/codes`),
    addProductCode: (productId, body) => call(`/products/${productId}/codes`, send('POST', body)),
    removeProductCode: (codeId) => call(`/product-codes/${codeId}`, { method: 'DELETE' }),
    initialLoad: (warehouseId) => call(`/warehouses/${warehouseId}/initial-load`),
    registerFound: (body) => call('/initial-load/found', send('POST', body)),
    takeBackFound: (body) => call('/initial-load/found/take-back', send('POST', body)),

    listOutbound: (warehouseId) => call(`/outbound?warehouse_id=${encodeURIComponent(warehouseId)}`),

    move: (body) => call('/movements', send('POST', body)),
    swap: (body) => call('/movements/swap', send('POST', body)),
    movements: (warehouseId) => call(`/warehouses/${warehouseId}/movements`),
    suggestions: (warehouseId) => call(`/warehouses/${warehouseId}/suggestions`),
    stockLevels: (warehouseId) => call(`/warehouses/${warehouseId}/stock-levels`),
    printLabels: (warehouseId, body) => call(`/warehouses/${warehouseId}/labels`, send('POST', body))
};
