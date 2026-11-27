/**
 * The 2D / 3D switch over a page's plan. Every page that shows a warehouse
 * on its plan adds the 3D view the same way, and the choice of view is
 * remembered from one page to the next.
 */
import { Plan3D } from './plan3d.js';

// The view the user last chose, 2D or 3D, for the next plan they open.
const VIEW_KEY = 'wms_plan_view';

/** The view the user last chose, 2D unless they chose 3D. */
function rememberedView() {
    try {
        return localStorage.getItem(VIEW_KEY) === '3D' ? '3D' : '2D';
    } catch (error) {
        return '2D';
    }
}

// The 3D view on screen: a page that mounts again replaces it.
let shown = null;

/**
 * Puts a 2D / 3D switch over a page's plan. The 3D view follows the 2D
 * plan — its items, its selection, its route — and a click on it selects on
 * the plan, so the page reacts as to a click on the 2D plan.
 *
 * @param {object} options
 * @param {PlanEditor} options.editor - The page's 2D plan.
 * @param {object} options.warehouse - width_m, length_m, height_m and outline.
 * @param {Function} options.typeOf - element → its kind.
 * @param {Map|Function} options.stock - What each location holds by label id, or a
 *     function that reads the warehouse's stock when the view first opens.
 * @param {Function} [options.marked] - element → whether the page points it out.
 * @param {Function} [options.onDrop] - (item | null, event), when something dragged from the
 *     page is dropped on the 3D view, as on the 2D plan.
 * @param {Function} [options.onCarry] - (label id, item), when a load is dragged in the 3D
 *     view from its location to an element.
 * @returns {{show: Function}} - show('2D' | '3D').
 */
export function attachPlan3D({ editor, warehouse, typeOf, stock, marked = () => false, onDrop = null, onCarry = null }) {
    if (shown) shown.dispose();
    shown = null;
    const bar = document.createElement('div');
    bar.className = 'plan-views';
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', 'Vista del plano');
    bar.innerHTML = `<button type="button" class="btn btn-small" data-plan-view="2D">Plano 2D</button>
        <button type="button" class="btn btn-small" data-plan-view="3D">Vista 3D</button>`;
    const host = document.createElement('div');
    host.className = 'plan-host plan-3d';
    host.hidden = true;
    editor.host.before(bar);
    editor.host.after(host);
    let viewer = null;
    const extras = () => ({ route: (editor.route || []).map(({ x, y }) => ({ x, y })),
                            openings: editor.openings || [],
                            marked: editor.items.filter((item) => item.entity !== 'AISLE' && marked(item)).map((item) => item.id) });
    editor.follow({
        setItems: (items) => viewer && viewer.setItems(items),
        select: (id) => viewer && viewer.select(id),
        refresh: () => viewer && viewer.setExtras(extras())
    });

    async function open() {
        viewer = new Plan3D({ host, warehouse, look: (item) => editor.look(item), typeOf,
                              onSelect: (id) => editor.select(id), onDrop, onCarry });
        shown = viewer;
        viewer.setExtras(extras());
        viewer.setItems(editor.items);
        viewer.select(editor.selectedId);
        if (!(await viewer.start())) return;
        try {
            const answer = stock instanceof Map ? stock : await stock();
            viewer.setStock(answer instanceof Map ? answer : new Map(answer.locations.map((one) => [one.label_id, one])));
        } catch (error) {
            viewer.notice('No se pudo leer el stock: los elementos se ven vacíos.');
        }
    }

    function show(which) {
        const in3D = which === '3D';
        editor.host.hidden = in3D;
        host.hidden = !in3D;
        bar.querySelectorAll('[data-plan-view]').forEach((button) => {
            const on = button.dataset.planView === which;
            button.setAttribute('aria-pressed', String(on));
            button.classList.toggle('btn-primary', on);
            button.classList.toggle('btn-ghost', !on);
        });
        try {
            localStorage.setItem(VIEW_KEY, which);
        } catch (error) {
            // Without storage the view still changes; it is only not remembered.
        }
        if (in3D && !viewer) open();
    }
    bar.addEventListener('click', (event) => {
        const button = event.target.closest('[data-plan-view]');
        if (button) show(button.dataset.planView);
    });
    show(rememberedView());
    return { show };
}
