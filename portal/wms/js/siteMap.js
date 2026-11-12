/**
 * The map of a facility: where it is (its pin) and its ground (the outline,
 * marked vertex by vertex). Leaflet, loaded by `index.html`, draws it over
 * satellite imagery (Esri) with the street map (OpenStreetMap) as the other
 * base layer.
 *
 * The outline is marked with a number of vertices given beforehand: each
 * click on the map adds the next one and the last one closes it. Once closed,
 * any vertex can be dragged to fit the ground better.
 */
import { metres } from './ui.js';
import { sides } from './geo.js';

// Where the map opens when the facility has no coordinates yet: Bolivia.
const COUNTRY_VIEW = { centre: [-16.5, -64.7], zoom: 5 };
const SITE_ZOOM = 18;
const MAX_ZOOM = 21;

const BASE_LAYERS = {
    'Satélite': ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
                 { maxNativeZoom: 19, attribution: 'Imágenes &copy; Esri' }],
    'Mapa': ['https://tile.openstreetmap.org/{z}/{x}/{y}.png',
             { maxNativeZoom: 19, attribution: '&copy; colaboradores de OpenStreetMap' }]
};

const OUTLINE_STYLE = { color: '#12796f', weight: 3, fillColor: '#12796f', fillOpacity: 0.18 };

const vertexIcon = (number) => window.L.divIcon({
    className: 'site-vertex', html: `<span>${number}</span>`, iconSize: [26, 26], iconAnchor: [13, 13]
});

/**
 * Mounts the map in `host`.
 *
 * @param {HTMLElement} host - An empty element with a height.
 * @param {object} options
 * @param {{lat: number, lng: number}|null} options.pin - The facility's coordinates.
 * @param {{lat: number, lng: number}[]} options.boundary - A closed outline, or none.
 * @param {Function} options.onPin - Called with the pin's new {lat, lng} after it is dragged.
 * @param {Function} options.onOutline - Called with {points, expected, closed} on every change.
 */
export function mountSiteMap(host, { pin, boundary, onPin, onOutline }) {
    const L = window.L;
    const map = L.map(host, { maxZoom: MAX_ZOOM });
    const layers = Object.fromEntries(Object.entries(BASE_LAYERS).map(([name, [url, options]]) =>
        [name, L.tileLayer(url, { ...options, maxZoom: MAX_ZOOM })]));
    layers['Satélite'].addTo(map);
    L.control.layers(layers, null, { position: 'topright' }).addTo(map);
    L.control.scale({ imperial: false }).addTo(map);

    let pinMarker = null;
    let points = (boundary || []).map((point) => ({ ...point }));
    let expected = points.length;
    let closed = points.length >= 3;
    const drawn = L.layerGroup().addTo(map);

    const report = () => onOutline({ points: points.map((point) => ({ ...point })), expected, closed });

    function placePin(lat, lng) {
        if (pinMarker) pinMarker.setLatLng([lat, lng]);
        else {
            pinMarker = L.marker([lat, lng], { draggable: true, title: 'Ubicación de la instalación' }).addTo(map);
            pinMarker.on('dragend', () => {
                const { lat: newLat, lng: newLng } = pinMarker.getLatLng();
                onPin({ lat: newLat, lng: newLng });
            });
        }
    }

    function redraw() {
        drawn.clearLayers();
        if (!points.length) return;
        const latLngs = points.map((point) => [point.lat, point.lng]);
        if (closed) {
            L.polygon(latLngs, OUTLINE_STYLE).addTo(drawn);
            sides(points).forEach((length, index) => {
                const next = points[(index + 1) % points.length];
                const middle = [(points[index].lat + next.lat) / 2, (points[index].lng + next.lng) / 2];
                L.tooltip({ permanent: true, direction: 'center', className: 'site-side' })
                    .setLatLng(middle).setContent(metres(Math.round(length * 10) / 10)).addTo(drawn);
            });
        } else if (points.length > 1) {
            L.polyline(latLngs, { ...OUTLINE_STYLE, dashArray: '6 6' }).addTo(drawn);
        }
        points.forEach((point, index) => {
            const marker = L.marker([point.lat, point.lng], {
                icon: vertexIcon(index + 1), draggable: closed, keyboard: false
            }).addTo(drawn);
            marker.on('drag', () => {
                const { lat, lng } = marker.getLatLng();
                points[index] = { lat, lng };
            });
            marker.on('dragend', () => {
                redraw();
                report();
            });
        });
    }

    map.on('click', (event) => {
        if (closed || !expected) return;
        points.push({ lat: event.latlng.lat, lng: event.latlng.lng });
        closed = points.length === expected;
        redraw();
        report();
    });

    if (pin && Number.isFinite(pin.lat) && Number.isFinite(pin.lng)) {
        placePin(pin.lat, pin.lng);
        map.setView([pin.lat, pin.lng], SITE_ZOOM);
    } else {
        map.setView(COUNTRY_VIEW.centre, COUNTRY_VIEW.zoom);
    }
    if (closed) map.fitBounds(L.latLngBounds(points.map((point) => [point.lat, point.lng])), { padding: [30, 30] });
    redraw();

    return {
        /** Centres the map on the coordinates and puts the pin there. */
        locate(lat, lng) {
            placePin(lat, lng);
            map.setView([lat, lng], SITE_ZOOM);
        },
        /** Starts a new outline of `count` vertices; the previous one is dropped. */
        start(count) {
            points = [];
            expected = count;
            closed = false;
            redraw();
            report();
        },
        /** Takes the last vertex back; a closed outline opens again. */
        undo() {
            if (!points.length) return;
            points.pop();
            closed = false;
            redraw();
            report();
        },
        /** Leaflet measures its box when shown: call after the map becomes visible. */
        refresh() {
            map.invalidateSize();
        },
        destroy() {
            map.remove();
        }
    };
}
