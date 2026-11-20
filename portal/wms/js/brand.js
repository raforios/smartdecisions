/**
 * The portal's look: BearSoft's, or VENDER's for the companies that come
 * through VENDER. The service says which one for the company of the session
 * (`/me`); it is remembered, so the sign-in page and the first paint of the
 * next visit already look right, and the demo's entry (`vender.html`) sets
 * it before anyone signs in. The colours live in css/brand-vender.css; here
 * only the switch, the logo and the tab icon.
 */
const STORAGE_KEY = 'wms_brand';
const DEFAULT_BRAND = 'BEARSOFT';
const LOOKS = {
    VENDER: { logo: 'assets/vender-logo.png',
              icons: { '32x32': 'assets/vender-favicon-32.png', '64x64': 'assets/vender-favicon-64.png' } }
};

/** The look remembered from the last session, or BearSoft's. */
export function rememberedBrand() {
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
export function applyBrand(brand) {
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
