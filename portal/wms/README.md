# WMS — Frontend

Static UI of the warehouse management system, signing in against AUTH.
No framework: HTML5, Vanilla JS (ES modules) and CSS3, on `portal/common/`.

Facilities, warehouses and the history of a facility's plan come from the
`wms` service (`js/services/WmsService.js`, under `/v1/wms`); `js/store.js`
shapes its answers for the pages. The inside of a warehouse (aisles and
elements) and its own history still live in the browser (`localStorage`)
until their step moves them to the service. «Crear el ejemplo» creates the
sample facility and its three warehouses on the service.

Leaflet 1.9.4 comes from cdnjs (`index.html`): satellite imagery from Esri
to mark the ground, OpenStreetMap as the other base layer.

## Layout

```
portal/wms/
├── index.html            page host; the frame is drawn by common/js/frame.js
├── login.html            sign-in (common/js/session/login.js)
├── common -> ../common   shared with SmartDecisions and SmartBilling
├── css/wms.css           the plan and its side panel
└── js/
    ├── app.js            menu and sections
    ├── config.js         AUTH URL and storage keys
    ├── codes.js          location codes: aisle, bay and side (A1P3R5N2)
    ├── geo.js            outlines: sides, perimeter, surface; within the site, no shared floor
    ├── outlineForm.js    vertex count, marking status and measures, shared by the outline forms
    ├── plan.js           SVG plan in metres: drag, snap, no overlaps
    ├── siteMap.js        Leaflet map: pin, fixed shapes, one outline marked vertex by vertex
    ├── store.js          the service's answers shaped for the pages; warehouse insides local
    ├── services/
    │   └── WmsService.js  every call to /v1/wms and the wording of its codes
    ├── ui.js             page helpers and the save bar
    └── pages/
        ├── FacilitiesPage.js    facilities: data, pin, outline and its measures
        ├── FacilityPlanPage.js  warehouses outlined inside the facility ground, on the map
        ├── WarehousePage.js     aisles and elements of a warehouse
        └── HistoryPage.js       saved versions and their changes
```

## Run locally

```bash
cd portal/wms && python3 -m http.server 8090 --bind 127.0.0.1
```
