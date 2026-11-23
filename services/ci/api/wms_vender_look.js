// The WMS portal seen through wms-vender.com shows nothing of BearSoft, even to
// those that never run its JavaScript (WhatsApp, link previews): BearSoft's icons
// and logo are answered with VENDER's.
var VENDER = {
    '/assets/favicon-bear-32.png': '/assets/vender-favicon-32.png',
    '/assets/favicon-bear-64.png': '/assets/vender-favicon-64.png',
    '/assets/apple-touch-icon.png': '/assets/vender-apple-touch-icon.png',
    '/assets/bear-face.jpg': '/assets/vender-logo.png',
    '/favicon.ico': '/assets/vender-favicon-64.png'
};

function handler(event) {
    var request = event.request;
    var host = request.headers.host ? request.headers.host.value : '';
    if (/(^|\.)wms-vender\.com$/.test(host) && VENDER[request.uri]) request.uri = VENDER[request.uri];
    return request;
}
