/**
 * The stock alarm of a warehouse for sale: each product's available stock
 * against the range of the catalog. Red at or below the minimum, yellow
 * within the warning margin above it, green inside the range and a soft
 * blue above the maximum, so the text stays readable.
 */
import { escapeHtml } from './ui.js';

const LEVELS = {
    BELOW_MIN: ['En el mínimo', 'level-below'],
    NEAR_MIN: ['Cerca del mínimo', 'level-near'],
    NORMAL: ['En rango', 'level-normal'],
    ABOVE_MAX: ['Sobre el máximo', 'level-above']
};

/** The level's name, for a cell or a sheet; empty without a range. */
export const levelText = (level) => (LEVELS[level] ? LEVELS[level][0] : '');

/** The level as a coloured badge; a dash without a range. */
export function levelBadge(level) {
    if (!LEVELS[level]) return '<span class="muted">—</span>';
    const [label, css] = LEVELS[level];
    return `<span class="level-badge ${css}">${label}</span>`;
}

/** Each product's level by SKU. */
export const levelsBySku = (levels) => new Map(levels.items.map((one) => [one.sku, one.level]));

/** The products at or near their minimum, as a panel; nothing when there are none. */
export function alarmMarkup(levels) {
    const alarmed = levels.items.filter((one) => one.level === 'BELOW_MIN' || one.level === 'NEAR_MIN');
    if (!alarmed.length) return '';
    return `
        <section class="sd-panel stock-alarm"><div class="sd-panel-head"><h2>Alarma de stock</h2></div>
            <ul class="change-list">${alarmed.map((one) => `<li>${levelBadge(one.level)}
                <span class="code">${escapeHtml(one.sku)}</span> ${escapeHtml(one.supplier)} ·
                <strong>${one.available} u.</strong> disponibles, mínimo ${one.stock_min_uni} u.</li>`).join('')}</ul>
        </section>`;
}
