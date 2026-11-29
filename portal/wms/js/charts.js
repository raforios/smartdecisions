/**
 * The WMS's charts, one look on every page: bars, stacked bars, a line and
 * the gauge of how full a warehouse is. Chart.js comes from the page
 * (index.html); without it a chart leaves its box empty and the page works.
 * A chart drawn again on the same canvas replaces the one before.
 */

/** The colours of the plan and the brand, read from the page's tokens. */
function tone(name, fallback) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

export const COLORS = {
    get blue() { return tone('--accent', '#2f6fb5'); },
    get teal() { return tone('--accent-2', '#12796f'); },
    get amber() { return tone('--plan-highlight', '#f59e0b'); },
    get red() { return tone('--danger', '#b4373a'); },
    get grey() { return tone('--muted', '#64748b'); },
    get light() { return tone('--plan-grid-major', '#cfdbea'); }
};

const number = (value) => Number(value).toLocaleString('es-BO', { maximumFractionDigits: 1 });

/** Draws a chart on a canvas, replacing the one it held. */
function draw(canvas, config) {
    if (!window.Chart || !canvas) return null;
    if (canvas.wmsChart) canvas.wmsChart.destroy();
    canvas.hidden = false;
    canvas.parentElement.querySelector('.sd-empty')?.remove();
    const font = tone('--font', 'system-ui');
    window.Chart.defaults.font.family = font;
    window.Chart.defaults.color = COLORS.grey;
    canvas.wmsChart = new window.Chart(canvas, config);
    return canvas.wmsChart;
}

/**
 * Bars, side by side or stacked, upright or lying.
 *
 * @param {HTMLCanvasElement} canvas
 * @param {object} chart
 * @param {string[]} chart.labels - One per bar or group.
 * @param {{label: string, data: number[], color: string}[]} chart.series
 * @param {boolean} [chart.stacked]
 * @param {boolean} [chart.lying] - Horizontal bars, for long labels.
 * @param {string} [chart.unit] - What the values count, for the tooltip.
 * @param {number} [chart.max] - The top of the value axis (100 for a percentage).
 */
export function bars(canvas, { labels, series, stacked = false, lying = false, unit = '', max }) {
    const value = lying ? 'x' : 'y';
    return draw(canvas, {
        type: 'bar',
        data: { labels, datasets: series.map((one) => ({ label: one.label, data: one.data,
            backgroundColor: one.color, borderRadius: 3, maxBarThickness: 36 })) },
        options: {
            indexAxis: lying ? 'y' : 'x', responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { display: series.length > 1, position: 'bottom', labels: { boxWidth: 10 } },
                tooltip: { callbacks: { label: (item) => `${item.dataset.label}: ${number(item.raw)}${unit}` } }
            },
            scales: {
                x: { stacked, grid: { display: value === 'x' }, beginAtZero: true, ...(value === 'x' ? { max } : {}),
                     ticks: value === 'x' ? { callback: (v) => number(v) } : {} },
                y: { stacked, grid: { display: value === 'y' }, beginAtZero: true, ...(value === 'y' ? { max } : {}),
                     ticks: value === 'y' ? { callback: (v) => number(v) } : {} }
            }
        }
    });
}

/** A line over the days, in percent. */
export function percentLine(canvas, { labels, label, data, color }) {
    return draw(canvas, {
        type: 'line',
        data: { labels, datasets: [{ label, data, borderColor: color, backgroundColor: color,
                                     tension: 0.3, pointRadius: 3, spanGaps: true }] },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false },
                       tooltip: { callbacks: { label: (item) => `${label}: ${number(item.raw)} %` } } },
            scales: { x: { grid: { display: false } },
                      y: { min: 0, max: 100, ticks: { callback: (v) => `${v} %` } } }
        }
    });
}

/** How full a warehouse is: a half ring with the percentage in the middle. */
export function gauge(canvas, percent) {
    const used = Math.max(0, Math.min(100, percent));
    const color = used >= 90 ? COLORS.red : used >= 75 ? COLORS.amber : COLORS.teal;
    const centre = {
        id: 'wmsGaugeText',
        afterDraw(chart) {
            const { ctx, chartArea } = chart;
            ctx.save();
            ctx.fillStyle = tone('--text-strong', '#0d1a31');
            ctx.font = `700 ${Math.round(chartArea.height / 5)}px ${tone('--font', 'system-ui')}`;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'alphabetic';
            ctx.fillText(`${Math.round(used)} %`, (chartArea.left + chartArea.right) / 2, chartArea.bottom - 6);
            ctx.restore();
        }
    };
    return draw(canvas, {
        type: 'doughnut',
        data: { labels: ['Ocupado', 'Libre'],
                datasets: [{ data: [used, 100 - used], backgroundColor: [color, COLORS.light], borderWidth: 0 }] },
        options: {
            responsive: true, maintainAspectRatio: false, rotation: -90, circumference: 180, cutout: '72%',
            plugins: { legend: { display: false },
                       tooltip: { callbacks: { label: (item) => `${item.label}: ${number(item.raw)} %` } } }
        },
        plugins: [centre]
    });
}

/** A chart with nothing to show: its box says why instead of drawing empty axes. */
export function empty(canvas, text) {
    if (!canvas) return;
    if (canvas.wmsChart) canvas.wmsChart.destroy();
    canvas.hidden = true;
    const box = canvas.parentElement;
    box.querySelector('.sd-empty')?.remove();
    box.insertAdjacentHTML('beforeend', `<p class="sd-empty">${text}</p>`);
}

/** A chart's box: its title over the canvas, the height of the common panels. */
export const chartBox = (id, title, small = false) => `
    <section class="card chart-card"><h3>${title}</h3>
        <div class="${small ? 'sd-chart-small' : 'sd-chart'}"><canvas id="${id}"></canvas></div></section>`;
