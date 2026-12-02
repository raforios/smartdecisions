# 🏭 WMS-Service 📦

The **warehouse management** service of BearSoft. It knows where each product physically is inside a client's warehouses and how it moves; the client's ERP (VENDER) knows how much there is.

-----

## 🎯 Main Purpose

  * **Layout:** a client has facilities, each outlined on the map by its vertices; inside, its warehouses, also outlined; inside each warehouse, aisles, racks, shelves, pallets and floor areas with their levels and capacity, and the doors and windows on its walls.
  * **Locations:** every place that holds products has a readable code (`A1P3R5N2`, built with the client's coding) and a fixed label id for its QR and barcode.
  * **VENDER** (contract v4, 18-nov-2026): its suppliers, its warehouses and its whole catalog arrive by API, each row found by VENDER's id; receipts and dispatch orders come of one supplier and one warehouse (the layout's warehouse matched to VENDER's code), in units and packages; the warehouse places and picks them on the plan and VENDER reads each one's status.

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
| `GET` | `/v1/wms/tenants` | ADMIN: the companies of the partner's channel with their own portal and database |
| `POST` | `/v1/wms/tenants` | ADMIN: gives a company its own portal (`subdomain`) and database (`wms_<subdomain>`, created in the shared instance, migrated, seeded and with VENDER's look); `TENANT_EXISTS`, `SUBDOMAIN_TAKEN`, `DATABASE_EXISTS` |
| `GET` | `/v1/wms/facilities` | The facilities the caller sees, each with its ground and measures: all for the company's managers, theirs for anybody else; another answers as if it did not exist, and so do its warehouses and their receipts and orders |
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
| `DELETE` | `/v1/wms/warehouses/{warehouse_id}` | Delete a warehouse being built with everything inside, with the receipts and orders that ran there before it went back to being built; its code is free again; refused in use (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}/status` | Put a warehouse in use (`IN_USE`), its layout as it stands the first version of its history; back to being built (`BUILDING`) only empty, its movements archived (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}/layout-versions` | The saved versions of the plan, latest first |
| `GET` | `/v1/wms/element-types` | The client's kinds of element; the common ones (rack, shelf, pallet, floor) the first time |
| `POST` | `/v1/wms/element-types` | Add a kind of element of the client's own (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/element-types/{element_type_id}` | Rename a kind, change its colour or, while no warehouse is in use, its letter (ADMIN, MANAGER) |
| `GET` | `/v1/wms/coding` | The client's coding: prefix of aisles and levels, separator, and whether it is locked |
| `PUT` | `/v1/wms/coding` | Write the client's coding, while no warehouse is in use (ADMIN, MANAGER) |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/layout` | The inside of a warehouse: its plan in metres, aisles (each with its priority by nearness to a loading door), elements and their locations, doors and windows |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}/layout` | Save the whole inside at once, doors and windows included (ADMIN, MANAGER) |
| `POST` | `/v1/wms/warehouses/{warehouse_id}/layout/proposal` | A proposed layout for a warehouse being built, as if it were empty, from one kind of element with its measures, the aisle width and the room kept free; nothing is saved (whoever designs the layout) |
| `POST` | `/v1/wms/warehouses/{warehouse_id}/labels` | The labels of its locations (all, some elements or an aisle) as a PDF: thermal 100 × 50 mm, an A4 sheet of 14 or an A3 sign; code, aisle name, Code 39 barcode of the code and a QR of the label id. Stored through FILES; answers its `file_key` |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/layout-versions` | The saved versions of the inside, latest first |
| `POST` | `/v1/wms/suppliers` | VENDER sends its suppliers (`Id`, `code`, `name`), found by VENDER's id; a code another id holds is set aside |
| `GET` | `/v1/wms/suppliers` | The client's suppliers |
| `POST` | `/v1/wms/vender-warehouses` | VENDER sends its warehouses (`Id`, `code`, `description`, `lat`/`lon`, `sale`): a reference each warehouse of the layout is matched to |
| `GET` | `/v1/wms/vender-warehouses` | VENDER's warehouses, each with the layout's warehouse matched to it |
| `POST` | `/v1/wms/catalog` | VENDER sends the client's catalog, always whole: each product by VENDER's id, of a supplier, its factor and the measures of its unit and package; what it no longer has is withdrawn. What cannot be taken is set aside with its reason |
| `POST` | `/v1/wms/catalog/file` | The catalog filled in the template (`tools/templates/build_wms_catalog_template.py`: Spanish headers, one row per product), uploaded through FILES; receives its `file_key`, reads it through FILES and removes it. Rows set aside are reported with their Excel row |
| `POST` | `/v1/wms/inbound` | VENDER sends a receipt of a supplier into a warehouse (by VENDER's code), its lines by SKU in units and packages, with VENDER's `Id` of the receipt in the body and `initial_load` when it is what a warehouse that already works holds (never placed by itself: the walk registers it); answers 202. A line out of the catalog, of another supplier, without quantity or with an expiry not its lot's is set aside with its reason; with none entering, nothing is recorded (REJECTED). Refused whole, also 202 and REJECTED with `reason`: a warehouse code VENDER never sent (`WAREHOUSE_NOT_FOUND`), an unknown supplier. Placed at once when the warehouse matched to VENDER's is in use (COMPLETED, or IN_PROGRESS with what found no room waiting); otherwise it waits (RECEIVED). Each line goes where the same product and lot are, then where the same product is, then to the nearest free location, as much as fits. A resend of the same `Id`: nothing different is `DUPLICATE_REQUEST`; other quantities never change it by themselves: the answer carries `CONFIRMATION_REQUIRED` with `differences` and the resend waits in `wms_receipt_replacements` (a newer one replaces it) until the warehouse applies or refuses it; when what is left no longer covers what it lowers, REJECTED `STOCK_ALREADY_TAKEN` at once and kept in `wms_discrepancies`. Another warehouse, supplier or a product it did not have: `DOCUMENT_MISMATCH`, kept nowhere |
| `GET` | `/v1/wms/inbound/{request_id}` | Where a receipt stands, per line how much was placed, in units; never where. `replacement`: its last resend with other quantities, `PENDING`, `APPLIED` or `REFUSED`, with its differences |
| `GET` | `/v1/wms/inbound?warehouse_id=` | The receipts to place, of a warehouse, latest first, each line with where each part of it went |
| `GET` | `/v1/wms/products` | The client's products with their name (when the catalog gives it), supplier, factor, measures, and whether they stand in the catalog |
| `GET` | `/v1/wms/integration-messages?day=` | What VENDER sent on a day (today by default): each message with how many items entered, those set aside with their reason, or the reason it was refused whole |
| `POST` | `/v1/wms/outbound` | VENDER sends a dispatch order of a supplier out of a warehouse (never one not for sale), with VENDER's `Id` of the order in the body; accepted (202) with the lines that can enter; VENDER already moved the stock, so it is taken out at once when the warehouse matched to VENDER's is in use: the lot asked first, then the other lots, oldest expiry first, each part a movement out of its location. What is not in stock waits (IN_PROGRESS) while a receipt still brings it; with nothing left to wait for it closes COMPLETED or SHORT. Not in use, it waits (RECEIVED). Refused whole like a receipt, or out of a warehouse not for sale, REJECTED with `reason`. A resend of the same `Id` is never applied: nothing different is `DUPLICATE_REQUEST`; other quantities are REJECTED `RESENT_WITH_DIFFERENCES`, with `differences`, and kept in `wms_discrepancies`; another warehouse, supplier or product: `DOCUMENT_MISMATCH` |
| `GET` | `/v1/wms/outbound/{order_id}` | Where an order stands for VENDER: per line taken out, short and what came of another lot; `reason: INVENTORY_BREAK` when it closed short |
| `GET` | `/v1/wms/outbound?warehouse_id=` | The orders with their guide: each line with the locations it is taken from (code, lot, expiry, quantity); a waiting one, under the warehouse matched to its VENDER warehouse |
| `POST` | `/v1/wms/movements` | Move part of what a location holds to another one, within what fits there. With `vehicle_id`, also the trips: the weight over what the vehicle carries, rounded up |
| `POST` | `/v1/wms/movements/swap` | Two locations exchange what they hold straight, each way recorded; if one does not fit where the other was, nothing moves. With `vehicle_id`, also the trips |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/suggestions` | Moves that would reorganize a warehouse, only suggestions: a product and lot spread over two locations comes together, what expires first goes to the location nearest a loading door that takes it, its lowest level first, a level below `WMS_NEARLY_EMPTY_PCT` goes into another that holds something. A location gives or takes, never both |
| `GET` | `/v1/wms/facilities/{facility_id}/vehicles` | The vehicles of a facility and what each carries by weight |
| `POST` | `/v1/wms/facilities/{facility_id}/vehicles` | Adds a vehicle (managers or the facility's person in charge) |
| `PUT` | `/v1/wms/vehicles/{vehicle_id}` | Changes a vehicle's name or capacity |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/stock-levels` | The stock alarm of a warehouse for sale: each product that moved through it, what is available (what it holds) and its level against the catalog's minimum and maximum (`BELOW_MIN`, `NEAR_MIN` within `WMS_STOCK_WARNING_PCT` above the minimum, `NORMAL`, `ABOVE_MAX`) |
| `DELETE` | `/v1/wms/vehicles/{vehicle_id}` | Takes a vehicle out of use; the row stays, inactive |
| `POST` | `/v1/wms/direct/inbound` | A receipt the warehouse registers without VENDER (VENDER's fields, no `Id`): placed at once like VENDER's; `WAREHOUSE_NOT_FOUND` for a facility the caller does not see |
| `POST` | `/v1/wms/direct/outbound` | The same for a dispatch order: taken out at once |
| `GET` | `/v1/wms/direct/pending` | For VENDER: the direct documents not confirmed yet (`RECEIPT` or `ORDER`, the WMS's `document_id`, VENDER's codes and the lines) |
| `POST` | `/v1/wms/direct/confirm` | For VENDER: gives a direct document its `Id` (`kind` as `RECEIPT`/`ORDER` or `INGRESO`/`SALIDA`); from then on VENDER's message with that `Id` is a resend. `DOCUMENT_NOT_FOUND`, `ALREADY_CONFIRMED`, `ID_TAKEN` |
| `GET` | `/v1/wms/reports/movements` | Receipts and orders between `date_from` and `date_to` by VENDER's date (`warehouse_id` optional; a facility's member, only its own): by document, each line with what VENDER sent and what was placed or taken out; by product, the totals; and the inconsistencies that arrived those days. `DATES_REVERSED` |
| `GET` | `/v1/wms/reports/indicators` | The indicators between `date_from` and `date_to` (`warehouse_id` optional; a facility's member, only its own): how full each warehouse and aisle is (average of its locations by volume), the receipts and orders by VENDER's date (each a truck that unloads or loads: count, units, fill rate, closed short, average hours from arrival to done, per day; the initial load is not counted), the lots held expired or expiring within `WMS_EXPIRY_WARNING_DAYS` (the client's own value in `wms_client_parameters` first), the inconsistencies by reason and the movements per operator. `DATES_REVERSED` |
| `GET` | `/v1/wms/replacements?status=&warehouse_id=` | The receipts resent with other quantities in one state (`PENDING` by default), oldest first, with their differences; a facility's member, only its own |
| `POST` | `/v1/wms/replacements/{id}/apply` | The person in charge or an operator confirms the other quantities: the receipt takes them, what grew is placed and what shrank taken back. `REPLACEMENT_NOT_FOUND` (also of a facility not seen), `ALREADY_DECIDED`, `STOCK_ALREADY_TAKEN` (stays pending) |
| `POST` | `/v1/wms/replacements/{id}/refuse` | Refuses them: the receipt stays and the resend is kept as an inconsistency (`REPLACEMENT_REFUSED`) |
| `GET` | `/v1/wms/codes?value=` | What a code read is: a location (by its label or its code), a product with its presentation (VENDER's barcode is the unit's), or `UNKNOWN` with `CODE_UNKNOWN` |
| `GET` | `/v1/wms/products/{product_id}/codes` | A product's codes: VENDER's barcode (`from_vender`, changed only in the catalog) and the client's |
| `POST` | `/v1/wms/products/{product_id}/codes` | Gives a product a code: its presentation (`UNIT`, `PACKAGE`) and kind (`BARCODE`, `QR`, `CLIENT`). `CODE_TAKEN` when a product (also as VENDER's barcode) or a location already has it |
| `DELETE` | `/v1/wms/product-codes/{code_id}` | Takes a code off its product; answers the product's codes left |
| `POST` | `/v1/wms/initial-load/found` | The walk of an initial load registers what it found: the location by its label, the product by SKU, its lot and units or packages. A FOUND movement into the location, off what is to place of that product and lot (oldest receipt first); beyond it, a surplus, only with `confirm_surplus` (else `SURPLUS_NOT_CONFIRMED`, nothing registered). `NO_INITIAL_LOAD` when VENDER sent none for that warehouse |
| `POST` | `/v1/wms/initial-load/found/take-back` | Takes back what the walk registered by mistake in a location (same body, no confirmation): the latest FOUND of that product and lot there first, each with an ADJUST out of the location that names it (`reverses_id`); what came off what is to place goes back to it and its receipt waits again. `MORE_THAN_FOUND` beyond what was registered there, `STOCK_NOT_HERE` when the location no longer holds it |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/initial-load` | The progress of the initial load and its differences with VENDER: per product and lot, and in total, what VENDER sent, what was found, what orders took before it was found, what is still to place and the surplus |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/movements` | The kárdex of a warehouse: every placement, move and pick, the latest first |
| `GET` | `/v1/wms/warehouses/{warehouse_id}/stock` | The locations that hold something: products, lots, quantities, how full by volume, and each one's expiry light (`GREEN`, `YELLOW`, `RED`, from its lot that expires first) with the company's ranges |
| `GET` | `/v1/wms/expiry-ranges` | The company's expiry ranges: more than `green_days` to expire is green, `red_days` or fewer red (`WMS_EXPIRY_GREEN_DAYS`, `WMS_EXPIRY_RED_DAYS`, or its own) |
| `PUT` | `/v1/wms/expiry-ranges` | Managers: keep the company's own expiry ranges (`RANGES_OUT_OF_ORDER` when red is not below green) |

How many units of a product fit in a location is the smallest of: how many its level's floor (turned either way) and height take when empty, how many its free volume takes, and how many its free weight takes when the level has a limit. Stock is never stored: it is what the movements brought into a location minus what they took out.

Outlines are vertices in order (`lat`, `lng`), at least three, closed implicitly. Surface, perimeter, sides and the box that holds an outline are computed on every answer, never stored (`services/wms_geometry.py`, the same rules as `portal/wms/js/geo.js`). A warehouse may lean on the ground's border or share a wall with another warehouse, never floor.

Inside a warehouse everything is in metres on the warehouse's own plan: x along its longest wall, y across it, from the corner of the box that holds its walls. The plan is fixed the first time the layout is read (`wms_warehouse_plans`), so reshaping the walls never moves what stands inside; a reshape that would leave an aisle or element outside is refused. Elements share no floor with each other nor with an aisle; aisles may cross. Aisles and elements turn to any angle around their own centre (`rotation_deg`, clockwise on the plan), to follow walls that are not at right angles; the walls and overlap checks use the turned rectangle. An aisle's module length is entered by the user: one side may be full and the other have gaps. Each level of an element is a location: its code is computed from where the element stands and the client's coding (`wms_codings`): the warehouse code the client writes, the aisle prefix and number, the kind's letter and the element number, the level prefix and number, joined by the client's separator (`A1P3R5N2`, `GAL-C1-RK5-NV2`; `A1X1` for an element without levels). A location's `label_id` never changes while its element exists. The numbers are sequential; the coding and the letters are locked once a warehouse of the client is in use. A warehouse and its facility keep history only while in use.

Doors and windows sit on a wall (`wall` n runs from vertex n to the next, the last to the first), at `offset_m` from vertex n, with their width and height; a window also has its sill (`sill_m`), a door none. Kinds: loading door, door for people, window. One off its wall or stepping on another of the same wall is refused (`OPENING_OFF_WALL`, `OPENINGS_OVERLAP`), and so is a reshape of the walls that would leave one off. An aisle's `priority` is 1 for the one whose middle is nearest to a loading door, then on (none without loading doors); it is worked out on every read, never stored. The layout of a warehouse being built can be proposed as if it were empty (`wms_layout_generator`): parallel aisles with rows of one kind of element back to back between them and a single row against the walls at the ends, as many as fit, along the way that holds more elements; the room along the walls and in front of each loading door (where unloads wait) stays free, an element out of irregular walls is left out, and each aisle runs as far as its elements. What is left beside the last aisle can become floor zones on an aisle of its own. The aisles are numbered from the nearest to a loading door. The proposal is a `LayoutIn` the portal loads into the editor, after warning that saving it removes every aisle and element inside (doors and windows stay); a warehouse in use gets none (`WAREHOUSE_IN_USE`), nor one where nothing fits (`NOTHING_FITS`). Placing a receipt uses the loading doors as a tie-break: when nothing else tells two locations apart, the nearest to a loading door goes first, before the code.

-----

## 🗄️ Tables

| Table | Holds |
| :--- | :--- |
| `wms_parameters` | The service's business values (`docs/parametros.md`) |
| `wms_facilities` | A client's site: data, coordinates, city |
| `wms_facility_members` | Who works in a facility: user e-mail, role (person in charge, who also designs its layout, or operator), active, and the facility's client (repeated so the rule holds per company); one active facility per user within each company |
| `wms_client_subdomains` | The subdomain of the portal a company with its own is reached by: one per company and one company per subdomain; and the database it has of its own, if any. Kept in the shared database: a company with `database_name` is served in that database of the same instance (owned by the service's user, migrated and seeded the first time a process opens it, `core/db_connection.py`); every other company in the shared one |
| `wms_facility_vertices` | The vertices of its ground, in order |
| `wms_warehouses` | A warehouse of a facility: the client's code (unique among the standing ones), name, height, status; inactive when removed |
| `wms_codings` | How a client codes its locations: aisle prefix, level prefix, separator |
| `wms_archived_movements` | The movements of a warehouse that went back to being built, with the codes of their locations |
| `wms_warehouse_vertices` | The vertices of its walls, in order |
| `wms_layout_versions` | One save of a facility's plan: number, note, who, when |
| `wms_layout_changes` | Each change of a version: entity, action, code before and after |
| `wms_suppliers` | A supplier of the client as VENDER keeps it: VENDER's id, code, name |
| `wms_vender_warehouses` | A warehouse as VENDER keeps it: VENDER's id, code, description, point, whether it is for sale; `wms_warehouses.vender_warehouse_id` matches a layout's warehouse to it |
| `wms_products` | A product of the client's catalog by VENDER's id and SKU: its name when the catalog gives it, supplier, factor, barcode, outer measures of the unit and the package, active (withdrawn, never deleted) |
| `wms_lots` | Its lots with their dates |
| `wms_product_codes` | The client's codes of a product, besides VENDER's barcode: code (unique per client), presentation, kind, who and when |
| `wms_integration_messages`, `wms_integration_issues` | Each message VENDER sent: kind, channel, who, when, how many entered, the receipt or order it created or the code it was refused with; and each item it set aside with its reason |
| `wms_inbound_requests` | A receipt from VENDER: VENDER's warehouse, the warehouse it ran in (empty while it waits), supplier, VENDER's id (unique per client), date, description, status, whether it is the initial load of a warehouse that already works (never placed by itself), and whether the warehouse registered it directly (no VENDER id until VENDER confirms it) |
| `wms_inbound_lines` | Its lines: product, lot, units and packages (a line a resend left out stays with nothing) |
| `wms_discrepancies`, `wms_discrepancy_lines` | A resend the WMS did not apply (the receipt or order, why, who, when) and, per product and lot, the units recorded and the units the resend brought |
| `wms_receipt_replacements`, `wms_receipt_replacement_lines` | A receipt resent with other quantities waiting for the warehouse (`PENDING`, `APPLIED`, `REFUSED`, who decided and when, the resend's date and description) and, per product and lot, the units and packages it brings with the lot's expiry and the units the receipt had when it came |
| `wms_vehicles` | A facility's forklifts or similar: name, what it carries in kg, active |
| `wms_movements` | The kárdex: each quantity of a product and lot, in base units, from a location, to one, or both; what it came from (a receipt line), who and when |
| `wms_outbound_orders`, `wms_outbound_lines` | A dispatch order from VENDER (VENDER's warehouse, the warehouse it ran in, supplier, VENDER's id, date, description, direct or not) and its lines: product, the lot asked for, units and packages |
| `wms_outbound_reservations` | What was taken out for a line from a location: one step of the guide; its movement points to it (`wms_movements.reservation_id`). During an initial load, what was not found yet comes from its line (`source_line_id`), with no location and no movement |
| `wms_warehouse_plans` | A warehouse's own plan: origin and angle, fixed once |
| `wms_element_types` | The client's kinds of element: code, name, letter in the codes, levels or not, colour |
| `wms_aisles` | The aisles of a warehouse: number, name, strip of floor, module length |
| `wms_elements` | Racks, shelves, pallets and floor areas: kind, aisle, number, place and size |
| `wms_openings` | Doors and windows of a warehouse: kind, name, wall, offset, width, height, sill |
| `wms_element_levels` | Each level of an element (a location): height, capacity in pallets and kilograms, label id |
| `wms_warehouse_layout_versions`, `wms_warehouse_layout_changes` | One save of a warehouse's inside and each of its changes |
| `wms_version_aisles`, `wms_version_elements`, `wms_version_element_levels`, `wms_version_openings` | The inside as it was in a version |
| `wms_version_warehouses`, `wms_version_warehouse_vertices` | The warehouses as they were in a version; the model's only redundancy, on purpose: the history is what the plan was then |

-----

## ⚙️ Configuration

`.env` keeps only configuration (CLAUDE.md §5): `HOST`, `PORT`, `APP_ENV`, `SECRET_KEY`, `ALGORITHM`, `TARGET_TIMEZONE`, `API_URL`, `REQUEST_TIMEOUT_SECONDS` and the database settings (`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DATABASE`, `DB_DIALECT`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_SSLMODE`), and for FILES `BUCKET_NAME`, `BUCKET_PATH` and `FILES_TIMEOUT_SECONDS`. `WMS_CLIENT_DOMAIN` is the domain whose subdomains are a company's own portal (`proani.wms-vender.com`): a company in `wms_client_subdomains` (the partner's channel) enters only through its subdomain, a subdomain lets no other company in, a company without one (BearSoft's) enters only through `WMS_BEARSOFT_HOST`, and a call without an `Origin` (VENDER, the app) is not concerned (`DOMAIN_NOT_ALLOWED`, 403).

-----

## 🧪 Tests

```bash
cd services/wms && python -m pytest -q
```

The tests run on an in-memory SQLite database (`tests/__init__.py`): no PostgreSQL and no network.
