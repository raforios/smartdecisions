/**
 * Tells the ES-module portals (SmartBilling, WMS) that a newer version was
 * published: an open tab keeps running the code it loaded until it reloads,
 * so after a deploy its users would go on with the old one without knowing.
 *
 * Every deploy writes `version.json` at the site's root. The portal reads it
 * when it opens, again every few minutes and whenever the tab comes back into
 * view, and when it changed it offers to reload. A site without the file
 * never warns.
 */
const VERSION_URL = 'version.json';
const CHECK_MS = 5 * 60000;

/** The version published now, or null when it cannot be read (offline, no file). */
async function publishedVersion() {
    try {
        const response = await fetch(`${VERSION_URL}?t=${Date.now()}`, { cache: 'no-store' });
        if (!response.ok) return null;
        // Without the file the site answers its index page, which is not JSON: no version.
        const answer = await response.json();
        return answer.version || null;
    } catch (error) {
        return null;
    }
}

/** The bar at the foot of the page that offers the reload; it can be closed and comes back on the next check. */
function showBar(product) {
    if (document.getElementById('sd-update-bar')) return;
    const bar = document.createElement('div');
    bar.id = 'sd-update-bar';
    bar.className = 'sd-update-bar';
    bar.setAttribute('role', 'status');
    bar.innerHTML = `<span>Hay una versión nueva de ${product}. Recarga para usarla; lo que ya guardaste no se pierde.</span>
        <button type="button" class="btn btn-primary btn-small" data-update="reload">Recargar</button>
        <button type="button" class="btn-icon" data-update="close" aria-label="Cerrar">×</button>`;
    bar.querySelector('[data-update="reload"]').addEventListener('click', () => window.location.reload());
    bar.querySelector('[data-update="close"]').addEventListener('click', () => bar.remove());
    document.body.append(bar);
}

/**
 * Starts watching for a newer version of the portal.
 *
 * @param {string} product - The product's name, as the bar says it («WMS», «SmartBilling»).
 */
export async function watchNewVersion(product) {
    const loaded = await publishedVersion();
    if (!loaded) return;
    const check = async () => {
        const now = await publishedVersion();
        if (now && now !== loaded) showBar(product);
    };
    setInterval(check, CHECK_MS);
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') check();
    });
}
