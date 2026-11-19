/**
 * What VENDER would send, for the demo while it is not connected: its
 * suppliers, its warehouses, the catalog of products, a receipt and a
 * dispatch order. Shaped as VENDER writes them (`docs/wms/contrato_api.md`,
 * version 4: `Id`, `warhouseCode`, `lote`…); dates as DETESIM's system
 * writes them.
 */

// 20261117: how DETESIM's system writes a date; the WMS takes it as it comes.
const today = () => new Date().toISOString().slice(0, 10).replace(/-/g, '');

const SUPPLIERS = [
    { Id: 1, code: 'PRO01', name: 'PROANI' },
    { Id: 2, code: 'MOL01', name: 'Molinos del Valle' }
];

const WAREHOUSES = [
    { Id: 1, code: '1', description: 'Almacen Central', lat: '0', lon: '0', sale: true },
    { Id: 2, code: '2', description: 'Almacen Danados', lat: '0', lon: '0', sale: false }
];

/**
 * A product: its name when VENDER gives it, its unit and its package of `factor` units, outer measures in
 * cm and kg, and its stock range.
 */
const product = (id, [sku, name], supplier, factor, unit, pack, barcode = '') => ({
    Id: id, sku, ...(name ? { name } : {}), supplier, factor, barcode,
    length_cm_uni: unit[0], width_cm_uni: unit[1], height_cm_uni: unit[2], weight_kg_uni: unit[3],
    length_cm_pack: pack[0], width_cm_pack: pack[1], height_cm_pack: pack[2], weight_kg_pack: pack[3],
    stockMinUni: 100, stockMaxUni: 1000
});

const PRODUCTS = [
    product(1, ['NUT-GALL-40', 'Balanceado gallinas 40 kg'], 'PRO01', 40, [80, 50, 15, 40.2], [120, 100, 165, 1630], '7771234500012'),
    product(2, ['NUT-CERD-40', 'Balanceado cerdos 40 kg'], 'PRO01', 40, [82, 52, 16, 40.3], [120, 100, 170, 1640]),
    product(3, ['NUT-POLL-25', 'Balanceado pollos 25 kg'], 'PRO01', 1, [70, 45, 12, 25.2], [70, 45, 12, 25.2]),
    product(4, ['SUP-VIT-1L', 'Suplemento vitamínico 1 L'], 'PRO01', 12, [10, 10, 25, 1.1], [32, 42, 26, 13.5]),
    product(5, ['SAL-MIN-25'], 'MOL01', 1, [60, 40, 12, 25.1], [60, 40, 12, 25.1])
];

export const sampleSuppliers = () => ({ kind: 'SUPLIER', items: SUPPLIERS });
export const sampleWarehouses = () => ({ kind: 'WAREHOUSE', items: WAREHOUSES });
export const sampleCatalog = () => ({ kind: 'CATALOG', items: PRODUCTS });

/** A receipt of PROANI into VENDER's warehouse `code`: pallets and loose units of several products. */
export function sampleReceipt(code) {
    return {
        kind: 'INGRESO', document_date: today(), supplier: 'PRO01', warhouseCode: code,
        description: 'Ingreso simulado',
        items: [
            { sku: 'NUT-GALL-40', units: 0, packages: 8, lote: 'L-2611-07', expiration: '20270507' },
            { sku: 'NUT-CERD-40', units: 15, packages: 2, lote: 'L-2610-21', expiration: '20270421' },
            { sku: 'NUT-POLL-25', units: 120, packages: 0, lote: 'L-2611-02', expiration: '20270202' },
            { sku: 'SUP-VIT-1L', units: 0, packages: 30, lote: 'V-2609-30', expiration: '20280930' }
        ]
    };
}

/** An order of PROANI out of VENDER's warehouse `code`: chicken feed of a lot. */
export function sampleOrder(code) {
    return {
        kind: 'SALIDA', document_date: today(), supplier: 'PRO01', warhouseCode: code,
        description: 'Pedido simulado',
        items: [{ sku: 'NUT-GALL-40', units: 60, packages: 0, lote: 'L-2611-07', expiration: '20270507' }]
    };
}
