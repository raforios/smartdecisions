/**
 * BillingService — every call the counter makes, in one place.
 *
 * The backend answers with data and stable codes; the wording of every code
 * lives here, so no screen shows a SCREAMING_SNAKE to a cashier.
 */
import { resolveBases, request } from '../../common/js/session/apiClient.js';
import { getToken } from '../../common/js/session/auth.js';
import { BILLING_URL, BILLING_URL_LOCAL } from '../config.js';

const BASES = resolveBases({ remote: BILLING_URL, local: BILLING_URL_LOCAL });
const ROOT = '/v1/billing';

/** What each code the service can answer means for the person reading it. */
export const ERRORS = {
    SKU_ALREADY_EXISTS: 'Ese código ya está en el catálogo.',
    PRODUCT_NOT_FOUND: 'Ese producto no está en el catálogo.',
    PRODUCT_INACTIVE: 'Ese producto está dado de baja.',
    LOT_NOT_FOUND: 'Ese lote ya no existe.',
    DUPLICATE_LINE: 'El producto está dos veces en la nota: súmalo en una sola línea.',
    INSUFFICIENT_STOCK: 'No hay unidades suficientes en estantería.',
    DISCOUNTS_DISABLED: 'Los descuentos están desactivados en la configuración.',
    DISCOUNT_ABOVE_LINE: 'El descuento no puede superar el importe de la línea.',
    SALE_NOT_FOUND: 'Esa nota no existe.',
    SALE_ALREADY_CANCELLED: 'Esa nota ya estaba anulada.',
    BUYER_REQUIRED: 'Falta el documento del comprador para emitir la factura.',
    CARD_WITHOUT_CARD_PAYMENT: 'Hay un número de tarjeta pero el pago no es con tarjeta.',
    INVALID_CARD_NUMBER: 'El número de tarjeta no es válido.',
    PRODUCT_NOT_HOMOLOGATED: 'Un producto no tiene sus códigos del SIN para facturar.',
    TOO_MANY_LINES: 'La nota tiene más líneas de las que admite una factura.',
    SIAT_UNREACHABLE: 'Impuestos Nacionales (SIAT) no responde ahora. Intenta en unos minutos.',
    SIAT_WSDL_MISSING: 'Falta la configuración del SIAT en el servicio.',
    SIAT_REFUSED: 'Impuestos Nacionales rechazó la factura: la venta no se registró.',
    SIAT_ISSUER_INCOMPLETE: 'Para facturar, completa el NIT y el municipio en Configuración.',
    CATALOG_NOT_SYNCED: 'Sincroniza los catálogos del SIN en Configuración antes de facturar.',
    CUSTOMER_NOT_FOUND: 'Ese cliente no está registrado.',
    INVOICE_NOT_YET_AT_SIN: 'Esa factura se emitió fuera de línea y todavía no llegó al SIN: se podrá anular cuando su paquete se valide.',
    BUYER_DOCUMENT_NOT_NUMERIC: 'El CI o NIT sólo puede tener números.',
    PAYMENTS_DO_NOT_ADD_UP: 'Los montos de las formas de pago no suman el total de la venta.',
    PAYMENT_REPEATED: 'Una forma de pago aparece dos veces.',
    PAYMENT_COMBINATION_UNKNOWN: 'El SIN no tiene código para esa combinación de formas de pago.',
    CANCELLATION_DEADLINE_PASSED: 'Ya pasó el plazo para anular esta factura (día 9 del mes siguiente).',
    SALE_NOT_INVOICED: 'Esa venta es una nota interna: no tiene factura ni QR.',
    CAFC_ALREADY_REGISTERED: 'Ese CAFC ya está registrado.',
    CAFC_NOT_FOUND: 'Ese CAFC no está registrado: regístralo primero.',
    NUMBER_OUTSIDE_CAFC: 'Ese número no está dentro del rango del CAFC.',
    NUMBER_ALREADY_TRANSCRIBED: 'Esa factura de papel ya se transcribió.',
    MANUAL_CONTINGENCY_NOT_FOUND: 'Esa contingencia no existe.',
    MANUAL_CONTINGENCY_SENT: 'Esa contingencia ya se envió al SIN: no admite más facturas.',
    ISSUED_OUTSIDE_EVENT: 'La fecha de la factura está fuera del inicio y el fin de la contingencia.',
    CUFD_NOT_KEPT: 'No hay un CUFD guardado para el inicio de esa contingencia: el sistema guarda los de los últimos 7 días.',
    INVOICING_DISABLED: 'La facturación está apagada: enciéndela en Configuración.',
    NOTHING_TO_SEND: 'Esa contingencia no tiene facturas transcritas.',
    BUYER_WITHOUT_EMAIL: 'El cliente no dio un correo: no hay a dónde enviar la factura.',
    MAIL_NOT_SENT: 'El correo no salió. La factura es válida igual; vuelve a enviarla en un rato.',
    CANCELLATION_REASON_REQUIRED: 'Elige el motivo de la anulación: el SIN lo exige.',
    LEGEND_NOT_FOUND: 'El SIN no tiene leyendas para la actividad del producto: revisa sus códigos.',
    PURCHASE_NOT_FOUND: 'Esa nota de compra no existe.',
    SHOP_NOT_FOUND: 'Todavía no configuraste el comercio.',
    SETTINGS_NOT_FOUND: 'Todavía no configuraste el comercio.',
    RETURN_WINDOW_INVALID: 'Para aceptar cambios o devoluciones elige el plazo: 24 o 48 horas.',
    POINT_OF_SALE_NOT_FOUND: 'El comercio no tiene un punto de venta activo.',
    ROLE_NOT_ALLOWED: 'Tu rol no permite esta acción.',
    CASH_SESSION_ALREADY_OPEN: 'Ya tienes una caja abierta.',
    CASH_SESSION_REQUIRED: 'Abre tu caja antes de vender.',
    CASH_SESSION_CLOSED: 'Esa caja ya está cerrada.',
    CASH_SESSION_EXPIRED: 'Tu caja de un día anterior sigue abierta: ciérrala antes de seguir.',
    CASH_SESSION_NOT_FOUND: 'No hay una caja abierta.',
    CLOSING_NOTE_REQUIRED: 'Para cerrar la caja de otra persona escribe una observación.',
    EXPENSE_EXCEEDS_CASH: 'El egreso supera el efectivo que hay en la caja.',
    EXPENSE_NOT_FOUND: 'Ese egreso no existe o ya estaba anulado.',
    SALE_CANCELLED: 'Esa venta está anulada: no admite devoluciones.',
    INVOICE_NOT_ACCEPTED: 'La factura todavía no está aceptada por el SIN: se podrá devolver cuando lo esté.',
    RETURN_DEADLINE_PASSED: 'Pasaron 18 meses desde la factura: el SIN ya no admite la devolución.',
    RETURN_EXCEEDS_SOLD: 'Se devuelven más unidades de las que quedan por devolver.',
    SKU_NOT_IN_SALE: 'Ese producto no está en la venta.',
    REFUND_ONLY_BY_RETURN: 'La devolución al cliente sólo la registra una nota de crédito-débito.',
    REFUND_TILL_CLOSED: 'La caja de esa operación ya está cerrada: lo que contó no se puede cambiar.',
    CREDIT_NOTE_NOT_FOUND: 'Esa nota de crédito-débito no existe.',
    CREDIT_NOTE_CANCELLED: 'Esa nota de crédito-débito ya estaba anulada.',
    SALE_HAS_RETURNS: 'La venta tiene devoluciones vigentes: anula primero sus notas de crédito-débito.',
    DOCUMENT_NOT_CANCELLED: 'Ese documento no está anulado.',
    NOT_CANCELLED_AT_SIN: 'Esa factura se anuló sólo aquí, no en Impuestos Nacionales: no se puede revertir.',
    ALREADY_REVERTED: 'La anulación de ese documento ya se revirtió una vez.',
    REVERSAL_DEADLINE_PASSED: 'La anulación se puede revertir hasta el día 9 del mes siguiente a la emisión.',
    CANCELLATION_REVERTED: 'Ese documento tuvo su anulación revertida: no se puede volver a anular.',
    PAYMENTS_DUE: 'Hay boletas de pago vencidas por pagar: el administrador debe pasarlas a pago externo para abrir la caja.',
    PAYABLE_NOT_FOUND: 'Esa cuenta por pagar no existe.',
    VOUCHER_NOT_FOUND: 'Esa boleta de pago no existe.',
    VOUCHER_NOT_DUE: 'Esa boleta no está por pagar.',
    VOUCHER_ON_CREDIT: 'Una boleta de pago no se paga a crédito.',
    VOUCHER_NEEDS_DOCUMENT: 'Falta el número de factura o recibo del proveedor.',
    EXPENSE_ON_CREDIT: 'Un egreso no se paga a crédito.',
    EXPENSE_CATEGORY_NOT_FOUND: 'Ese tipo de egreso no existe.',
    EXPENSE_CATEGORY_INACTIVE: 'Ese tipo de egreso está desactivado.',
    EXPENSE_CATEGORY_EXISTS: 'Ya hay un tipo de egreso con ese nombre.',
    EXPENSE_ALREADY_CANCELLED: 'Ese egreso ya estaba anulado.',
    EXPENSE_NOT_YOURS: 'Sólo quien registró el egreso o un gerente puede anularlo.',
    EXPENSE_NEEDS_INVOICE: 'Este tipo de egreso exige el número de factura.',
    EXPENSE_NEEDS_RECEIPT_OR_REASON: 'Escribe el número de recibo o la justificación del gasto.',
    SUPPLIER_NOT_FOUND: 'Ese proveedor no está registrado.',
    ORDER_NOT_FOUND: 'Esa orden de compra no existe.',
    ORDER_NOT_DRAFT: 'La orden ya no es un borrador: no se puede modificar.',
    ORDER_NOT_CONFIRMED: 'La orden no está confirmada: no se recibe.',
    ORDER_ALREADY_CANCELLED: 'La orden ya estaba anulada.',
    ORDER_NEEDS_SUPPLIER: 'Elige el proveedor antes de confirmar la orden.',
    ORDER_PRODUCT_REPEATED: 'Un producto está dos veces en la orden.',
    ORDER_SUPPLIER_MISMATCH: 'La entrega es de otro proveedor que el de la orden.',
    ORDER_LINE_NOT_FOUND: 'La orden no pide ese producto.',
    ORDER_LINE_EXCEEDED: 'Llega más de lo que la orden tiene pendiente.',
    ORDER_NEEDS_DELIVERY_DATE: 'Falta la fecha de entrega acordada con el proveedor.',
    ORDER_NEEDS_PAYMENTS: 'Falta el plan de pagos de la orden.',
    ORDER_SINGLE_PAYMENT_ON_DELIVERY: 'Al contado hay un solo pago, el día de la entrega.',
    ORDER_PAYMENT_BEFORE_DELIVERY: 'Ninguna cuota puede vencer antes de la entrega.',
    ORDER_PARTLY_RECEIVED_ON_CREDIT: 'La orden a crédito ya recibió parte de lo pedido: no se anula.',
    ORDER_PAYMENT_MISMATCH: 'La forma de pago no es la que se acordó en la orden.',
    ORDER_HAS_ITS_PLAN: 'La orden ya trae su plan de pagos.',
    CREDIT_NEEDS_INSTALLMENTS: 'Una compra a crédito necesita sus cuotas.',
    INSTALLMENTS_WITHOUT_CREDIT: 'Las cuotas son sólo para una compra a crédito.',
    INSTALLMENTS_OUT_OF_ORDER: 'Las cuotas deben ir en orden de vencimiento, sin fechas repetidas.',
    INSTALLMENT_DUE_IN_THE_PAST: 'Una cuota no puede vencer en el pasado.',
    INSTALLMENTS_DO_NOT_ADD_UP: 'Las cuotas no suman el total.',
    CREDIT_NEEDS_CUSTOMER: 'Una venta a crédito necesita el documento del cliente.',
    RECEIVABLE_NOT_FOUND: 'Esa cuenta por cobrar no existe.',
    RECEIVABLE_NOT_OPEN: 'Esa cuenta ya está pagada.',
    INSTALLMENT_NOT_FOUND: 'Esa cuota no existe.',
    COLLECTION_EXCEEDS_BALANCE: 'El cobro supera lo que debe la cuota.',
    COLLECTION_ON_CREDIT: 'Un cobro no se registra a crédito.',
    COLLECTION_NOT_FOUND: 'Ese cobro no existe.',
    SALE_HAS_COLLECTIONS: 'La venta tiene cobros: anúlalos primero.',
    INVOICE_NOT_REJECTED: 'Esa factura no está rechazada: no hace falta emitirla de nuevo.',
    RETURNS_DISABLED: 'El comercio no acepta devoluciones (Configuración).',
    RETURN_WINDOW_PASSED: 'Pasó el plazo del comercio para devoluciones.',
    RETURN_ON_CREDIT_SALE: 'Una venta a crédito no tiene devoluciones.',
    EXCHANGES_DISABLED: 'El comercio no acepta cambios (Configuración).',
    EXCHANGE_WINDOW_PASSED: 'Pasó el plazo del comercio para cambios.',
    EXCHANGE_ON_CREDIT_SALE: 'Una venta a crédito no tiene cambios.',
    EXCHANGE_FOR_LESS: 'Una factura se cambia sólo por el mismo valor o más.',
    EXCHANGE_DIFFERENCE_ON_CREDIT: 'La diferencia de un cambio se paga al contado.',
    SUPPLIER_TYPE_NOT_FOUND: 'Ese tipo de proveedor no existe.',
    SUPPLIER_TYPE_ALREADY_EXISTS: 'Ya hay un tipo de proveedor con ese nombre.',
    SUPPLIER_ALREADY_EXISTS: 'Ya hay un proveedor con ese NIT.',
    CATEGORY_NOT_FOUND: 'Esa categoría no existe.',
    CATEGORY_ALREADY_EXISTS: 'Ya hay una categoría con ese nombre.',
    MANUFACTURER_NOT_FOUND: 'El laboratorio debe ser un proveedor registrado de un tipo que fabrica.',
    INITIAL_LINE_INCOMPLETE: 'Cada línea del inventario inicial necesita costo, precio y una cantidad positiva.',
    ADJUSTMENT_LINE_WITHOUT_LOT: 'Elige el lote que se ajusta.',
    TRANSFER_SAME_BRANCH: 'Un traspaso va entre dos sucursales distintas.'
};

/** What each payment method is called on screen. */
export const PAYMENT_LABELS = {
    CASH: 'Efectivo',
    BANK_TRANSFER: 'Transferencia bancaria',
    MOBILE_WALLET: 'Billetera móvil',
    DEBIT_CARD: 'Tarjeta de débito',
    CREDIT_CARD: 'Tarjeta de crédito',
    CREDIT: 'A crédito'
};

/** The methods offered when selling. */
export const SALE_PAYMENT_METHODS = ['CASH', 'BANK_TRANSFER', 'MOBILE_WALLET', 'DEBIT_CARD',
                                     'CREDIT_CARD'];

/** What each unit of the closed catalogue is called on screen, in offering order. */
export const UNIT_LABELS = {
    UNIT: 'Unidad',
    PACK: 'Paquete',
    BOX: 'Caja',
    DOZEN: 'Docena',
    KILOGRAM: 'Kilogramo',
    GRAM: 'Gramo',
    LITER: 'Litro',
    MILLILITER: 'Mililitro',
    METER: 'Metro',
    SERVICE: 'Servicio'
};

/** Whether a method is a card, which carries the card number. */
export const isCard = (method) => method === 'DEBIT_CARD' || method === 'CREDIT_CARD';

/** Where a payment voucher of a purchase stands, on screen. */
export const VOUCHER_LABELS = {
    SCHEDULED: 'Programada',
    DUE: 'Por pagar',
    EXTERNAL: 'Pago externo',
    PAID: 'Pagada',
    CANCELLED: 'Anulada'
};

/** The sentence for an error, or the fallback when the code is unknown. */
export function errorText(error, fallback) {
    return ERRORS[error?.code] || error?.message || fallback;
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
        const error = new Error(detail || `Error ${response.status} en el servicio.`);
        error.status = response.status;
        if (typeof detail === 'string' && /^[A-Z][A-Z0-9_]+$/.test(detail)) {
            error.code = detail;
        }
        throw error;
    }
    return payload;
}

const query = (params) => {
    const search = new URLSearchParams(
        Object.entries(params || {}).filter(([, value]) => value !== null && value !== '')
    ).toString();
    return search ? `?${search}` : '';
};

export const BillingService = {
    dashboard: (params) => call(`/dashboard${query(params)}`),

    getShop: () => call('/shop'),
    saveShop: (body) => call('/shop', { method: 'PUT', body: JSON.stringify(body) }),
    getInvoicing: () => call('/shop/invoicing'),
    saveInvoicing: (body) => call('/shop/invoicing',
                                  { method: 'PUT', body: JSON.stringify(body) }),
    listBranches: () => call('/branches'),
    updateBranch: (id, body) => call(`/branches/${encodeURIComponent(id)}`,
                                     { method: 'PATCH', body: JSON.stringify(body) }),
    getSettings: () => loadSettings(),

    listProducts: (params) => call(`/products${query(params)}`),
    getProduct: (sku) => call(`/products/${encodeURIComponent(sku)}`),
    createProduct: (body) => call('/products', { method: 'POST', body: JSON.stringify(body) }),
    updateProduct: (sku, body) => call(`/products/${encodeURIComponent(sku)}`,
                                       { method: 'PATCH', body: JSON.stringify(body) }),

    lots: (sku, params) => call(`/products/${encodeURIComponent(sku)}/lots${query(params)}`),
    repriceLot: (sku, lotId, salePrice) => call(
        `/products/${encodeURIComponent(sku)}/lots/${encodeURIComponent(lotId)}`,
        { method: 'PATCH', body: JSON.stringify({ sale_price: salePrice }) }
    ),

    listSuppliers: () => call('/suppliers'),
    createSupplier: (body) => call('/suppliers', { method: 'POST', body: JSON.stringify(body) }),
    updateSupplier: (id, body) => call(`/suppliers/${encodeURIComponent(id)}`,
                                       { method: 'PATCH', body: JSON.stringify(body) }),
    listSupplierTypes: () => call('/supplier-types'),
    createSupplierType: (body) => call('/supplier-types',
                                       { method: 'POST', body: JSON.stringify(body) }),
    updateSupplierType: (id, body) => call(`/supplier-types/${encodeURIComponent(id)}`,
                                           { method: 'PATCH', body: JSON.stringify(body) }),
    listCategories: () => call('/categories'),
    adjustInventory: (body) => call('/inventory/adjustments',
                                    { method: 'POST', body: JSON.stringify(body) }),
    listMovements: (params) => call(`/inventory/movements${query(params)}`),
    listOrders: (params) => call(`/purchase-orders${query(params)}`),
    getOrder: (id) => call(`/purchase-orders/${encodeURIComponent(id)}`),
    createOrder: (body) => call('/purchase-orders', { method: 'POST', body: JSON.stringify(body) }),
    updateOrder: (id, body) => call(`/purchase-orders/${encodeURIComponent(id)}`,
                                    { method: 'PUT', body: JSON.stringify(body) }),
    confirmOrder: (id) => call(`/purchase-orders/${encodeURIComponent(id)}/confirm`,
                               { method: 'POST' }),
    cancelOrder: (id) => call(`/purchase-orders/${encodeURIComponent(id)}/cancel`,
                              { method: 'POST' }),
    listPurchases: (params) => call(`/purchases${query(params)}`),
    getPurchase: (id) => call(`/purchases/${encodeURIComponent(id)}`),
    receivePurchase: (body) => call('/purchases', { method: 'POST', body: JSON.stringify(body) }),

    listSales: (params) => call(`/sales${query(params)}`),
    getSale: (id) => call(`/sales/${encodeURIComponent(id)}`),
    saleQr: (id) => call(`/sales/${encodeURIComponent(id)}/qr`),
    resendInvoice: (id) => call(`/sales/${encodeURIComponent(id)}/invoice/mail`,
                                { method: 'POST' }),
    submitInvoice: (id) => call(`/sales/${encodeURIComponent(id)}/invoice/submit`,
                                { method: 'POST' }),
    issueSale: (body) => call('/sales', { method: 'POST', body: JSON.stringify(body) }),
    cancelSale: (id, reasonCode = null) => call(`/sales/${encodeURIComponent(id)}/cancel`, {
        method: 'POST', body: JSON.stringify({ reason_code: reasonCode })
    }),

    exchangeSale: (id, body) => call(`/sales/${encodeURIComponent(id)}/exchange`, {
        method: 'POST', body: JSON.stringify(body)
    }),
    reissueInvoice: (id, buyer) => call(`/sales/${encodeURIComponent(id)}/invoice`, {
        method: 'POST', body: JSON.stringify({ buyer })
    }),
    listReceivables: (params) => call(`/receivables${query(params)}`),
    collect: (id, body) => call(`/receivables/${encodeURIComponent(id)}/collections`, {
        method: 'POST', body: JSON.stringify(body)
    }),
    cancelCollection: (id) => call(`/receivables/collections/${encodeURIComponent(id)}`,
                                   { method: 'DELETE' }),
    listReturns: (id) => call(`/sales/${encodeURIComponent(id)}/returns`),
    returnSale: (id, lines) => call(`/sales/${encodeURIComponent(id)}/returns`, {
        method: 'POST', body: JSON.stringify({ lines })
    }),
    returnQr: (id, noteId) => call(
        `/sales/${encodeURIComponent(id)}/returns/${encodeURIComponent(noteId)}/qr`
    ),
    submitReturn: (id, noteId) => call(
        `/sales/${encodeURIComponent(id)}/returns/${encodeURIComponent(noteId)}/submit`,
        { method: 'POST' }
    ),
    reissueReturn: (id, noteId) => call(
        `/sales/${encodeURIComponent(id)}/returns/${encodeURIComponent(noteId)}/reissue`,
        { method: 'POST' }
    ),
    cancelReturn: (id, noteId, reasonCode) => call(
        `/sales/${encodeURIComponent(id)}/returns/${encodeURIComponent(noteId)}/cancel`,
        { method: 'POST', body: JSON.stringify({ reason_code: reasonCode }) }
    ),

    revertSale: (id) => call(`/sales/${encodeURIComponent(id)}/revert-cancellation`,
                             { method: 'POST' }),
    revertReturn: (id, noteId) => call(
        `/sales/${encodeURIComponent(id)}/returns/${encodeURIComponent(noteId)}/revert-cancellation`,
        { method: 'POST' }
    ),

    listCustomers: () => call('/customers'),
    getCustomer: (document) => call(`/customers/${encodeURIComponent(document)}`),
    updateCustomer: (document, body) => call(`/customers/${encodeURIComponent(document)}`,
                                             { method: 'PATCH', body: JSON.stringify(body) }),

    siatCodes: () => call('/siat/codes'),
    contingency: () => call('/siat/contingency'),
    startContingency: (event) => call('/siat/contingency', {
        method: 'POST', body: JSON.stringify({ event })
    }),
    recoverContingency: () => call('/siat/contingency/recover', { method: 'POST' }),
    listCafcs: () => call('/siat/cafc'),
    registerCafc: (body) => call('/siat/cafc', { method: 'POST', body: JSON.stringify(body) }),
    listManualContingencies: () => call('/siat/manual-contingencies'),
    openManualContingency: (body) => call('/siat/manual-contingencies', {
        method: 'POST', body: JSON.stringify(body)
    }),
    transcribeInvoice: (id, body) => call(
        `/siat/manual-contingencies/${encodeURIComponent(id)}/invoices`,
        { method: 'POST', body: JSON.stringify(body) }
    ),
    sendManualContingency: (id) => call(
        `/siat/manual-contingencies/${encodeURIComponent(id)}/send`, { method: 'POST' }
    ),
    syncSiatCatalogs: () => call('/siat/catalogs/sync', { method: 'POST' }),
    siatCatalog: (name) => call(`/siat/catalogs/${encodeURIComponent(name)}`),

    openTill: (openingCash) => call('/cash/sessions', {
        method: 'POST', body: JSON.stringify({ opening_cash: openingCash })
    }),
    currentTill: () => call('/cash/sessions/current'),
    listTills: (params) => call(`/cash/sessions${query(params)}`),
    getTill: (id) => call(`/cash/sessions/${encodeURIComponent(id)}`),
    listExpenseCategories: () => call('/expense-categories'),
    createExpenseCategory: (body) => call('/expense-categories',
                                          { method: 'POST', body: JSON.stringify(body) }),
    updateExpenseCategory: (id, body) => call(`/expense-categories/${encodeURIComponent(id)}`,
                                              { method: 'PUT', body: JSON.stringify(body) }),
    addExpense: (body) => call('/expenses', { method: 'POST', body: JSON.stringify(body) }),
    cancelExpense: (id) => call(`/expenses/${encodeURIComponent(id)}/cancel`,
                                { method: 'POST' }),
    dueVouchers: () => call('/payables/due'),
    listPayables: (params) => call(`/payables${query(params)}`),
    getPayable: (id) => call(`/payables/${encodeURIComponent(id)}`),
    takeOutVoucher: (payableId, number) => call(
        `/payables/${encodeURIComponent(payableId)}/vouchers/${number}/take-out`,
        { method: 'POST' }
    ),
    payVoucher: (payableId, number, body) => call(
        `/payables/${encodeURIComponent(payableId)}/vouchers/${number}/pay`,
        { method: 'POST', body: JSON.stringify(body) }
    ),
    closeTill: (id, body) => call(`/cash/sessions/${encodeURIComponent(id)}/close`,
                                  { method: 'POST', body: JSON.stringify(body) }),
    tillAlerts: () => call('/cash/alerts')
};

/**
 * The user's open till, or null if they have none. A 404 is not an error
 * here: it is the answer «you have not opened the till yet».
 */
export async function currentTillOrNull() {
    try {
        return await BillingService.currentTill();
    } catch (error) {
        if (error.code === 'CASH_SESSION_NOT_FOUND') return null;
        throw error;
    }
}

/** The windows for returns and exchanges a shop chooses from; the service validates them. */
export const RETURN_WINDOWS = [24, 48];

/**
 * The branch and point of sale the shop sells from: the first active ones, by
 * the SIN's number, as the service picks them.
 */
export function workingPoint(branches) {
    const active = (branches || []).filter((branch) => branch.is_active)
        .sort((first, second) => first.sin_code - second.sin_code);
    for (const branch of active) {
        const point = branch.points_of_sale.filter((one) => one.is_active)
            .sort((first, second) => first.sin_code - second.sin_code)[0];
        if (point) return { branch, point };
    }
    return { branch: null, point: null };
}

/**
 * Everything the screens print and check about the shop, in one object: its
 * own data, how it invoices and the branch it sells from (address, phone and
 * municipality go on the ticket). A shop not set up answers SHOP_NOT_FOUND.
 */
async function loadSettings() {
    const shop = await BillingService.getShop();
    const [invoicing, branches] = await Promise.all([
        BillingService.getInvoicing(), BillingService.listBranches()
    ]);
    const { branch, point } = workingPoint(branches.items);
    return {
        ...shop,
        ...invoicing,
        document: invoicing.nit,
        address: branch?.address ?? null,
        phone: branch?.phone ?? null,
        municipality: branch?.municipality ?? null,
        branch_id: branch?.id ?? null,
        branch: branch?.sin_code ?? null,
        point_of_sale: point?.sin_code ?? null
    };
}
