/**
 * What VENDER would send, for the demo while it is not connected: the
 * catalog of products, a receipt of one product, the initial load of a
 * warehouse with several products of different presentations and measures,
 * and a dispatch order. Shaped as the contract says
 * (`docs/wms/contrato_api.md`); dates as DETESIM's system writes them.
 */

// 20261117: how DETESIM's system writes a date; the WMS takes it as it comes.
const today = () => new Date().toISOString().slice(0, 10).replace(/-/g, '');
const stampNow = () => new Date().toISOString().replace(/\D/g, '').slice(0, 14);

/** The catalog's products: their presentations with outer measures in cm and kg. */
const PRODUCTS = {
    layers: {
        sku: 'NUT-GALL-40', description: 'Alimento balanceado gallinas ponedoras 40 kg', category: 'Avícola',
        brand: 'PROANI', tracks_lot: true, tracks_expiry: true,
        presentations: [
            { unit: 'SACO', factor: 1, length_cm: 80, width_cm: 50, height_cm: 15, weight_kg: 40.2 },
            { unit: 'PALET', factor: 40, length_cm: 120, width_cm: 100, height_cm: 165, weight_kg: 1630 }
        ]
    },
    pigs: {
        sku: 'NUT-CERD-40', description: 'Alimento balanceado cerdos engorde 40 kg', category: 'Porcino',
        brand: 'PROANI', tracks_lot: true, tracks_expiry: true,
        presentations: [
            { unit: 'SACO', factor: 1, length_cm: 82, width_cm: 52, height_cm: 16, weight_kg: 40.3 },
            { unit: 'PALET', factor: 40, length_cm: 120, width_cm: 100, height_cm: 170, weight_kg: 1640 }
        ]
    },
    chicks: {
        sku: 'NUT-POLL-25', description: 'Iniciador pollitos 25 kg', category: 'Avícola',
        brand: 'PROANI', tracks_lot: true, tracks_expiry: true,
        presentations: [
            { unit: 'BOLSA', factor: 1, length_cm: 70, width_cm: 45, height_cm: 12, weight_kg: 25.2 }
        ]
    },
    vitamins: {
        sku: 'SUP-VIT-1L', description: 'Suplemento vitamínico 1 L', category: 'Suplementos',
        brand: 'PROANI', tracks_lot: true, tracks_expiry: true,
        presentations: [
            { unit: 'FRASCO', factor: 1, length_cm: 10, width_cm: 10, height_cm: 25, weight_kg: 1.1 },
            { unit: 'CAJA', factor: 12, length_cm: 32, width_cm: 42, height_cm: 26, weight_kg: 13.5 }
        ]
    },
    salt: {
        sku: 'SAL-MIN-25', description: 'Sal mineralizada 25 kg', category: 'Suplementos',
        brand: 'PROANI', tracks_lot: false, tracks_expiry: false,
        presentations: [
            { unit: 'BOLSA', factor: 1, length_cm: 60, width_cm: 40, height_cm: 12, weight_kg: 25.1 }
        ]
    }
};

/** The whole catalog, as its first message: every product with its presentations. */
export function sampleCatalog() {
    return { document_date: today(), items: Object.values(PRODUCTS) };
}

/** A receipt of chicken feed, like the contract's example. */
export function sampleReceipt(city) {
    const reference = `SIM-${stampNow()}`;
    return { key: reference, body: {
        kind: 'RECEIPT', city, reference, document_date: today(),
        supplier: { code: 'P-0045', name: 'Molinos del Valle S.R.L.' },
        lines: [{ sku: PRODUCTS.layers.sku, unit: 'SACO', quantity: 320, lot: 'L-2611-07', expiry_date: '2027-05-07' }]
    } };
}

/** The initial load of the warehouse: what it holds the day the WMS starts. */
export function sampleInitialLoad(city) {
    const reference = `INI-${stampNow()}`;
    return { key: reference, body: {
        kind: 'INITIAL', city, reference, document_date: today(),
        lines: [
            { sku: PRODUCTS.layers.sku, unit: 'SACO', quantity: 200, lot: 'L-2610-15', expiry_date: '2027-04-15' },
            { sku: PRODUCTS.pigs.sku, unit: 'SACO', quantity: 150, lot: 'L-2610-21', expiry_date: '2027-04-21' },
            { sku: PRODUCTS.chicks.sku, unit: 'BOLSA', quantity: 120, lot: 'L-2611-02', expiry_date: '2027-02-02' },
            { sku: PRODUCTS.vitamins.sku, unit: 'CAJA', quantity: 30, lot: 'V-2609-30', expiry_date: '2028-09-30' },
            { sku: PRODUCTS.salt.sku, unit: 'BOLSA', quantity: 80 }
        ]
    } };
}

/** A dispatch order of chicken feed for a farm on route R-07. */
export function sampleOrder(city) {
    const number = `PD-${stampNow()}`;
    return { key: number, body: {
        city, order_number: number, document_date: today(),
        delivery_date: new Date(Date.now() + 86400000).toISOString().slice(0, 10).replace(/-/g, ''),
        customer: { code: 'C-0091', name: 'Agropecuaria San Juan' }, route_code: 'R-07', truck_code: '2345-XYZ',
        lines: [{ sku: 'NUT-GALL-40', unit: 'SACO', quantity: 60 }]
    } };
}
