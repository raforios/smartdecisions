/**
 * The map of a facility: where it is (its pin), its ground and its
 * warehouses. Leaflet, loaded by `index.html`, draws it over satellite
 * imagery (Esri) with the street map (OpenStreetMap) as the other base layer.
 *
 * One outline at a time is edited: it is marked with a number of vertices
 * given beforehand, each click on the map adds the next one and the last one
 * closes it. Once closed, any vertex can be dragged to fit better. A click
 * near a vertex of the shapes already drawn (the ground, the other
 * warehouses) takes that exact point, so two buildings can share a wall.
 */
import { metres } from './ui.js';
import { sides } from './geo.js';

// Where the map opens when the facility has no coordinates yet: Bolivia.
const COUNTRY_VIEW = { centre: [-16.5, -64.7], zoom: 5 };
const SITE_ZOOM = 18;
const MAX_ZOOM = 21;
// How close to a drawn vertex a click takes it, in screen pixels.
const SNAP_PX = 12;

const BASE_LAYERS = {
    'Satélite': ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
                 { maxNativeZoom: 19, attribution: 'Imágenes &copy; Esri' }],
    'Mapa': ['https://tile.openstreetmap.org/{z}/{x}/{y}.png',
             { maxNativeZoom: 19, attribution: '&copy; colaboradores de OpenStreetMap' }]
};

const OUTLINE_STYLE = { color: '#12796f', weight: 3, fillColor: '#12796f', fillOpacity: 0.18 };
const SHAPE_STYLES = {
    site: { color: '#f2c94c', weight: 2, dashArray: '8 6', fill: false, interactive: false },
    warehouse: { color: '#5aa2f0', weight: 2, fillColor: '#2f6fb5', fillOpacity: 0.35 },
    // A warehouse VENDER keeps not for sale (prizes, exchanges, expired…), in amber.
    noSale: { color: '#e8a33c', weight: 2, fillColor: '#c47f1a', fillOpacity: 0.4 },
    selected: { color: '#12796f', weight: 3, fillColor: '#12796f', fillOpacity: 0.35 }
};

const vertexIcon = (number) => window.L.divIcon({
    className: 'site-vertex', html: `<span>${number}</span>`, iconSize: [26, 26], iconAnchor: [13, 13]
});

const toLatLngs = (points) => points.map((point) => [point.lat, point.lng]);

/**
 * Mounts the map in `host`.
 *
 * @param {HTMLElement} host - An empty element with a height.
 * @param {object} options
 * @param {{lat: number, lng: number}|null} [options.pin] - The facility's coordinates.
 * @param {{lat: number, lng: number}[]} [options.boundary] - A closed outline to edit, or none.
 * @param {object[]} [options.shapes] - Fixed shapes: {id, points, label, kind: site|warehouse|selected}.
 * @param {boolean} [options.readOnly] - Only shows; nothing is marked.
 * @param {Function} [options.onPin] - Called with the pin's new {lat, lng} after it is placed or dragged;
 *     given, a map without a pin opens where the browser is.
 * @param {Function} [options.onOutline] - Called with {points, expected, closed} on every change.
 * @param {Function} [options.onShape] - Called with a shape's id when it is clicked.
 */
export function mountSiteMap(host, options) {
    const { pin, boundary, readOnly, onPin, onOutline = () => {}, onShape = () => {} } = options;
    const L = window.L;
    const map = L.map(host, { maxZoom: MAX_ZOOM });
    const layers = Object.fromEntries(Object.entries(BASE_LAYERS).map(([name, [url, settings]]) =>
        [name, L.tileLayer(url, { ...settings, maxZoom: MAX_ZOOM })]));
    layers['Satélite'].addTo(map);
    L.control.layers(layers, null, { position: 'topright' }).addTo(map);
    L.control.scale({ imperial: false }).addTo(map);

    let pinMarker = null;
    let shapes = options.shapes || [];
    let points = (boundary || []).map((point) => ({ ...point }));
    let expected = points.length;
    let closed = points.length >= 3;
    const fixed = L.layerGroup().addTo(map);
    const drawn = L.layerGroup().addTo(map);

    const report = () => onOutline({ points: points.map((point) => ({ ...point })), expected, closed });
    const drawing = () => !readOnly && expected > 0 && !closed;

    function placePin(lat, lng) {
        if (pinMarker) {
            pinMarker.setLatLng([lat, lng]);
            return;
        }
        pinMarker = L.marker([lat, lng], { draggable: Boolean(onPin) && !readOnly,
                                           title: 'Ubicación de la instalación' }).addTo(map);
        pinMarker.on('dragend', () => {
            const { lat: newLat, lng: newLng } = pinMarker.getLatLng();
            onPin({ lat: newLat, lng: newLng });
        });
    }

    function sideLabels(outline, group) {
        sides(outline).forEach((length, index) => {
            const next = outline[(index + 1) % outline.length];
            const middle = [(outline[index].lat + next.lat) / 2, (outline[index].lng + next.lng) / 2];
            L.tooltip({ permanent: true, direction: 'center', className: 'site-side' })
                .setLatLng(middle).setContent(metres(Math.round(length * 10) / 10)).addTo(group);
        });
    }

    function redrawShapes() {
        fixed.clearLayers();
        shapes.forEach((shape) => {
            const polygon = L.polygon(toLatLngs(shape.points), SHAPE_STYLES[shape.kind]).addTo(fixed);
            if (shape.label) {
                polygon.bindTooltip(shape.label, { permanent: true, direction: 'center', className: 'site-label' });
            }
            if (shape.kind !== 'site') polygon.on('click', () => { if (!drawing()) onShape(shape.id); });
        });
    }

    function redraw() {
        drawn.clearLayers();
        if (!points.length) return;
        if (closed) {
            L.polygon(toLatLngs(points), { ...OUTLINE_STYLE, interactive: false }).addTo(drawn);
            sideLabels(points, drawn);
        } else if (points.length > 1) {
            L.polyline(toLatLngs(points), { ...OUTLINE_STYLE, dashArray: '6 6', interactive: false }).addTo(drawn);
        }
        if (readOnly) return;
        points.forEach((point, index) => {
            const marker = L.marker([point.lat, point.lng], {
                icon: vertexIcon(index + 1), draggable: closed, keyboard: false
            }).addTo(drawn);
            marker.on('drag', () => {
                const { lat, lng } = marker.getLatLng();
                points[index] = { lat, lng };
            });
            marker.on('dragend', () => {
                points[index] = snap(marker.getLatLng());
                redraw();
                report();
            });
        });
    }

    /** The nearest vertex of a fixed shape within reach of the click, or the click itself. */
    function snap(latLng) {
        const clicked = map.latLngToContainerPoint(latLng);
        let best = null;
        let bestDistance = SNAP_PX;
        shapes.flatMap((shape) => shape.points).forEach((vertex) => {
            const gap = clicked.distanceTo(map.latLngToContainerPoint([vertex.lat, vertex.lng]));
            if (gap <= bestDistance) {
                best = vertex;
                bestDistance = gap;
            }
        });
        return best ? { lat: best.lat, lng: best.lng } : { lat: latLng.lat, lng: latLng.lng };
    }

    map.on('click', (event) => {
        if (!drawing()) {
            // With nothing being marked, a click puts the facility's pin there.
            if (onPin && !readOnly) {
                placePin(event.latlng.lat, event.latlng.lng);
                onPin({ lat: event.latlng.lat, lng: event.latlng.lng });
            }
            return;
        }
        points.push(snap(event.latlng));
        closed = points.length === expected;
        redraw();
        report();
    });

    /**
     * Nobody knows their site's coordinates by heart: a new facility opens
     * where the browser is (it asks the user once) and the pin starts there.
     * Refused or unknown, the map stays on the country.
     */
    function startWhereTheBrowserIs() {
        if (!navigator.geolocation) return;
        navigator.geolocation.getCurrentPosition(({ coords }) => {
            if (pinMarker) return;
            placePin(coords.latitude, coords.longitude);
            map.setView([coords.latitude, coords.longitude], SITE_ZOOM);
            onPin({ lat: coords.latitude, lng: coords.longitude });
        }, () => {}, { enableHighAccuracy: true, timeout: 10000 });
    }

    function fit(outline) {
        if (outline && outline.length) map.fitBounds(L.latLngBounds(toLatLngs(outline)), { padding: [30, 30] });
    }

    if (pin && Number.isFinite(pin.lat) && Number.isFinite(pin.lng)) {
        placePin(pin.lat, pin.lng);
        map.setView([pin.lat, pin.lng], SITE_ZOOM);
    } else {
        map.setView(COUNTRY_VIEW.centre, COUNTRY_VIEW.zoom);
        if (onPin) startWhereTheBrowserIs();
    }
    const site = shapes.find((shape) => shape.kind === 'site');
    fit(closed ? points : site?.points);
    redrawShapes();
    redraw();

    return {
        /** Centres the map on the coordinates and puts the pin there. */
        locate(lat, lng) {
            placePin(lat, lng);
            map.setView([lat, lng], SITE_ZOOM);
        },
        /** Replaces the fixed shapes. */
        setShapes(next) {
            shapes = next;
            redrawShapes();
        },
        /** Edits a closed outline already marked (or none: nothing is being marked). */
        edit(outline) {
            points = (outline || []).map((point) => ({ ...point }));
            expected = points.length;
            closed = points.length >= 3;
            redraw();
            report();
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
        fit,
        /** Leaflet measures its box when shown: call after the map becomes visible. */
        refresh() {
            map.invalidateSize();
        },
        destroy() {
            map.remove();
        }
    };
}
