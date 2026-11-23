/**
 * The portal's look: BearSoft's, or VENDER's for the companies that come
 * through VENDER. The service says which one for the company of the session
 * (`/me`); it is remembered, so the sign-in page and the first paint of the
 * next visit already look right, and the demo's entry (`vender.html`) sets
 * it before anyone signs in. Each of the two domains has its own look, over
 * all of that: wms-vender.com and its subdomains are VENDER's and
 * wms.bearsoft.com.bo is BearSoft's, whoever signs in. The colours live in css/brand-vender.css;
 * here only the switch, the logo and the tab icon.
 */
const STORAGE_KEY = 'wms_brand';
const DEFAULT_BRAND = 'BEARSOFT';
// The look each domain shows: VENDER's on wms-vender.com and every client's subdomain of it
// (proani.wms-vender.com…), BearSoft's on wms.bearsoft.com.bo. The first paint of index.html and
// login.html reads the same rule.
const domainBrand = () => {
    const host = window.location.hostname;
    if (/(^|\.)wms-vender\.com$/.test(host)) return 'VENDER';
    return host === 'wms.bearsoft.com.bo' ? 'BEARSOFT' : null;
};
const LOOKS = {
    VENDER: { logo: 'assets/vender-logo.png',
              icons: { '32x32': 'assets/vender-favicon-32.png', '64x64': 'assets/vender-favicon-64.png' } }
};

/** The domain's look; elsewhere, the one remembered from the last session, or BearSoft's. */
export function rememberedBrand() {
    if (domainBrand()) return domainBrand();
    try {
        return localStorage.getItem(STORAGE_KEY) || DEFAULT_BRAND;
    } catch (error) {
        return DEFAULT_BRAND;
    }
}

/** An image or icon shows the look's file, or its own when the look has none. */
function swap(element, attribute, wanted) {
    if (!element) return;
    if (element.dataset.ownSource === undefined) element.dataset.ownSource = element.getAttribute(attribute);
    element.setAttribute(attribute, wanted || element.dataset.ownSource);
}

/** Puts the page in a look and remembers it. */
export function applyBrand(wanted) {
    const brand = domainBrand() || wanted;
    const look = LOOKS[brand];
    try {
        localStorage.setItem(STORAGE_KEY, brand);
    } catch (error) {
        // Without storage the look still applies; it is only not remembered.
    }
    if (look) document.documentElement.dataset.brand = brand.toLowerCase();
    else delete document.documentElement.dataset.brand;
    document.querySelectorAll('.sd-brand img, .login-mark img').forEach((image) => swap(image, 'src', look?.logo));
    document.querySelectorAll('link[rel="icon"][sizes]').forEach((icon) =>
        swap(icon, 'href', look?.icons[icon.getAttribute('sizes')]));
}

applyBrand(rememberedBrand());
