# 🏭 WMS-Service 📦

The **warehouse management** service of BearSoft. It knows where each product physically is inside a client's warehouses and how it moves; the client's ERP (VENDER) knows how much there is.

-----

## 🎯 Main Purpose

  * **Layout:** a client has facilities, each outlined on the map by its vertices; inside, its warehouses, also outlined; inside each warehouse, aisles, racks, shelves, pallets and floor areas with their levels and capacity.
  * **Locations:** every place that holds products has a readable code (`A1P3R5N2`, built with the client's coding) and a fixed label id for its QR and barcode.
  * **VENDER:** receipts (initial load and incoming goods) and dispatch orders arrive by API, identified only by client and city; the warehouse places and picks them on the plan and VENDER is told when each one was processed.

-----

## 🛠️ Technologies

  * **Language:** Python 3.14 🐍
  * **Web Framework:** FastAPI ✨
  * **ASGI Server:** Uvicorn 🚀
  * **Database:** PostgreSQL (shared RDS instance, own database `wms` and user; SQLAlchemy). One transaction per request (`GET_DB_TRANSACTION`).
  * **Migrations:** Alembic (`migrations/`, version table `wms_alembic_version`), applied on startup by `prepare_database` in `main.py`: an empty database is created from the models and sealed at the last revision; one made before Alembic gets its missing tables, is sealed at `0001_baseline` and migrated. Every change to an existing table is a new revision.
  * **Data Validation:** Pydantic V2
  * **Cloud Platform:** AWS Lambda (`Mangum`) behind `api.bearsoft.com.bo`, inside the private network

-----

## 🚀 API Endpoints

All of them require `Authorization: Bearer <jwt>` unless stated otherwise.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/v1/wms/health` | Public healthcheck |
| `GET` | `/v1/wms/health/tables` | State of every table (ADMIN) |
| `GET` | `/v1/wms/docs` | Swagger UI |
| `GET` | `/v1/wms/me` | Who is calling: every facility (ADMIN, MANAGER) or the one they work in, with their role there |
| `GET` | `/v1/wms/facilities` | The facilities the caller sees, each with its ground and measures: all for the company's managers, theirs for anybody else; another answers as if it did not exist, and so do its warehouses and the receipts and orders of another city |
| `GET` | `/v1/wms/facilities/{facility_id}/members` | Who works in a facility and as what (`RESPONSIBLE`, `OPERATOR`) |
| `PUT` | `/v1/wms/facilities/{facility_id}/members` | ADMIN, MANAGER: give a user a role in a facility; refused while they work in another |
| `DELETE` | `/v1/wms/facilities/{facility_id}/members/{email}` | ADMIN, MANAGER: take a user out of a facility (the row stays, inactive) |
| `POST` | `/v1/wms/facilities` | Register a facility with its closed ground (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}` | One facility |
| `PUT` | `/v1/wms/facilities/{facility_id}` | Correct a facility or reshape its ground; every warehouse must still fit (ADMIN, MANAGER) |
| `DELETE` | `/v1/wms/facilities/{facility_id}` | Delete a facility with its warehouses at once, when none is in use (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}/warehouses` | Its active warehouses, with code, walls and measures |
| `POST` | `/v1/wms/facilities/{facility_id}/warehouses` | Add a warehouse inside the ground, sharing no floor (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}` | Rename, change the height of or reshape a warehouse (ADMIN, MANAGER) |
| `DELETE` | `/v1/wms/warehouses/{warehouse_id}` | Delete a warehouse being built with everything inside, test stock included; its code is free again; refused in use (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}/status` | Put a warehouse in use (`IN_USE`), its layout as it stands the first version of its history; back to being built (`BUILDING`) only empty, its movements archived (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}/layout-versions` | The saved versions of the plan, latest first |
| `GET` | `/v1/wms/element-types` | The client's kinds of element; the common ones (rack, shelf, pallet, floor) the first time |
| `POST` | `/v1/wms/element-types` | Add a kind of element of the client's own (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/element-types/{element_type_id}` | Rename a kind, change its colour or, while no warehouse is in use, its letter (ADMIN, MANAGER) |
| `GET` | `/v1/wms/coding` | The client's coding: prefix of aisles and levels, separator, and whether it is locked |
| `PUT` | `/v1/wms/coding` | Write the client's coding, while no warehouse is in use (ADMIN, MANAGER) |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/layout` | The inside of a warehouse: its plan in metres, aisles, elements and their locations |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}/layout` | Save the whole inside at once (ADMIN, MANAGER) |
| `POST` | `/v1/wms/warehouses/{warehouse_id}/labels` | The labels of its locations (all, some elements or an aisle) as a PDF: thermal 100 × 50 mm, an A4 sheet of 14 or an A3 sign; code, aisle name, Code 39 barcode of the code and a QR of the label id. Stored through FILES; answers its `file_key` |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/layout-versions` | The saved versions of the inside, latest first |
| `POST` | `/v1/wms/catalog` | VENDER sends the client's catalog of products, whole the first time and then its changes; `active: false` withdraws a product. What cannot be taken is set aside with its reason |
| `POST` | `/v1/wms/catalog/file` | The catalog filled in the template (`tools/templates/build_wms_catalog_template.py`: Spanish headers, one row per presentation), uploaded through FILES; receives its `file_key`, reads it through FILES and removes it. Rows set aside are reported with their Excel row |
| `POST` | `/v1/wms/inbound` | VENDER sends a receipt (initial load or goods that arrive) by city, its lines by SKU; header `Idempotency-Key`; answers 202. A line out of the catalog, of a presentation the product lacks, or without the lot or expiry its product tracks is set aside with its reason; with none entering, nothing is recorded (REJECTED) |
| `GET` | `/v1/wms/inbound/{request_id}` | Where a receipt stands, per line how much was placed; never where |
| `GET` | `/v1/wms/inbound?city=` | The receipts to place, of a city, latest first, each line with its product and where each part of it went |
| `GET` | `/v1/wms/products` | The client's products with their presentations and measures, and whether they stand in the catalog |
| `GET` | `/v1/wms/inbound/{request_id}/lines/{line_number}/proposal?label_id=` | How much of a line fits where it was dropped and where the rest would go, nearest first (the same rack, then its warehouse by distance); without a location, the locations already holding the product first |
| `POST` | `/v1/wms/inbound/{request_id}/placements` | Place part or all of a line where the warehouse decided; refused beyond what is pending or what fits; the receipt completes when every line is placed |
| `POST` | `/v1/wms/outbound` | VENDER sends a dispatch order by city; header `Idempotency-Key`; accepted (202) with the lines whose product is in the catalog, set aside at once, oldest expiry first; the rest set aside with its reason |
| `GET` | `/v1/wms/outbound/{order_id}` | Where an order stands for VENDER: per line done and short; `reason: INVENTORY_BREAK` when it fell short |
| `GET` | `/v1/wms/outbound?city=` | The orders to pick, each line with the locations set aside (code, lot, expiry, quantity) |
| `POST` | `/v1/wms/outbound/{order_id}/picks` | A product of the order taken out, like a shopping list (all set aside, or less); the order ends COMPLETED or SHORT |
| `POST` | `/v1/wms/movements` | Move part of what a location holds to another one, within what fits there; what is set aside for an order does not move. With `vehicle_id`, also the trips: the weight over what the vehicle carries, rounded up |
| `POST` | `/v1/wms/movements/swap` | Two locations exchange what they hold straight, each way recorded; if one does not fit where the other was, nothing moves. With `vehicle_id`, also the trips |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/suggestions` | Moves that would reorganize a warehouse, only suggestions: a product and lot spread over two locations comes together, what expires first comes down to a first level, a level below `WMS_NEARLY_EMPTY_PCT` goes into another that holds something. A location gives or takes, never both; what an order set aside is left out |
| `GET` | `/v1/wms/facilities/{facility_id}/vehicles` | The vehicles of a facility and what each carries by weight |
| `POST` | `/v1/wms/facilities/{facility_id}/vehicles` | Adds a vehicle (managers or the facility's person in charge) |
| `PUT` | `/v1/wms/vehicles/{vehicle_id}` | Changes a vehicle's name or capacity |
| `DELETE` | `/v1/wms/vehicles/{vehicle_id}` | Takes a vehicle out of use; the row stays, inactive |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/movements` | The kárdex of a warehouse: every placement, move and pick, the latest first |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/stock` | The locations that hold something: products, lots, quantities, how full by volume |

How much of a presentation fits in a location is the smallest of: how many its level's floor (turned either way) and height take when empty, how many its free volume takes, and how many its free weight takes when the level has a limit. Stock is never stored: it is what the movements brought into a location minus what they took out.

Outlines are vertices in order (`lat`, `lng`), at least three, closed implicitly. Surface, perimeter, sides and the box that holds an outline are computed on every answer, never stored (`services/wms_geometry.py`, the same rules as `portal/wms/js/geo.js`). A warehouse may lean on the ground's border or share a wall with another warehouse, never floor.

Inside a warehouse everything is in metres on the warehouse's own plan: x along its longest wall, y across it, from the corner of the box that holds its walls. The plan is fixed the first time the layout is read (`wms_warehouse_plans`), so reshaping the walls never moves what stands inside; a reshape that would leave an aisle or element outside is refused. Elements share no floor with each other nor with an aisle; aisles may cross. Aisles and elements turn to any angle around their own centre (`rotation_deg`, clockwise on the plan), to follow walls that are not at right angles; the walls and overlap checks use the turned rectangle. An aisle's module length is entered by the user: one side may be full and the other have gaps. Each level of an element is a location: its code is computed from where the element stands and the client's coding (`wms_codings`): the warehouse code the client writes, the aisle prefix and number, the kind's letter and the element number, the level prefix and number, joined by the client's separator (`A1P3R5N2`, `GAL-C1-RK5-NV2`; `A1X1` for an element without levels). A location's `label_id` never changes while its element exists. The numbers are sequential; the coding and the letters are locked once a warehouse of the client is in use. A warehouse and its facility keep history only while in use.

-----

## 🗄️ Tables

| Table | Holds |
| :--- | :--- |
| `wms_parameters` | The service's business values (`docs/parametros.md`) |
| `wms_facilities` | A client's site: data, coordinates, city (VENDER routes by city) |
| `wms_facility_members` | Who works in a facility: user e-mail, role (person in charge, who also designs its layout, or operator), active, and the facility's client (repeated so the rule holds per company); one active facility per user within each company |
| `wms_facility_vertices` | The vertices of its ground, in order |
| `wms_warehouses` | A warehouse of a facility: the client's code (unique among the standing ones), name, height, status; inactive when removed |
| `wms_codings` | How a client codes its locations: aisle prefix, level prefix, separator |
| `wms_archived_movements` | The movements of a warehouse that went back to being built, with the codes of their locations |
| `wms_warehouse_vertices` | The vertices of its walls, in order |
| `wms_layout_versions` | One save of a facility's plan: number, note, who, when |
| `wms_layout_changes` | Each change of a version: entity, action, code before and after |
| `wms_products` | A product of the client's catalog by its VENDER SKU: description, category, brand, lot and expiry control, base unit, active (withdrawn, never deleted) |
| `wms_product_units` | Its presentations: factor to the base unit, barcode, outer measures in cm, weight |
| `wms_lots` | Its lots with their dates |
| `wms_inbound_requests` | A receipt from VENDER for a city: kind, reference, supplier, idempotency key and the hash of what arrived, status |
| `wms_inbound_lines` | Its lines: product, presentation, quantity, lot |
| `wms_vehicles` | A facility's forklifts or similar: name, what it carries in kg, active |
| `wms_movements` | The kárdex: each quantity of a product and lot, in base units, from a location, to one, or both; what it came from (a receipt line), who and when |
| `wms_outbound_orders`, `wms_outbound_lines` | A dispatch order from VENDER for a city and its lines as sent (SKU, presentation, lot), with the product when known |
| `wms_outbound_reservations` | What was set aside for a line in a location; still set aside is it minus its picks (`wms_movements.reservation_id`) |
| `wms_warehouse_plans` | A warehouse's own plan: origin and angle, fixed once |
| `wms_element_types` | The client's kinds of element: code, name, letter in the codes, levels or not, colour |
| `wms_aisles` | The aisles of a warehouse: number, name, strip of floor, module length |
| `wms_elements` | Racks, shelves, pallets and floor areas: kind, aisle, number, place and size |
| `wms_element_levels` | Each level of an element (a location): height, capacity in pallets and kilograms, label id |
| `wms_warehouse_layout_versions`, `wms_warehouse_layout_changes` | One save of a warehouse's inside and each of its changes |
| `wms_version_aisles`, `wms_version_elements`, `wms_version_element_levels` | The inside as it was in a version |
| `wms_version_warehouses`, `wms_version_warehouse_vertices` | The warehouses as they were in a version; the model's only redundancy, on purpose: the history is what the plan was then |

-----

## ⚙️ Configuration

`.env` keeps only configuration (CLAUDE.md §5): `HOST`, `PORT`, `APP_ENV`, `SECRET_KEY`, `ALGORITHM`, `TARGET_TIMEZONE`, `API_URL`, `REQUEST_TIMEOUT_SECONDS` and the database settings (`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DATABASE`, `DB_DIALECT`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_SSLMODE`), and for FILES `BUCKET_NAME`, `BUCKET_PATH` and `FILES_TIMEOUT_SECONDS`.

-----

## 🧪 Tests

```bash
cd services/wms && python -m pytest -q
```

The tests run on an in-memory SQLite database (`tests/__init__.py`): no PostgreSQL and no network.
