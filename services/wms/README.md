# 🏭 WMS-Service 📦

The **warehouse management** service of BearSoft. It knows where each product physically is inside a client's warehouses and how it moves; the client's ERP (VENDER) knows how much there is.

-----

## 🎯 Main Purpose

  * **Layout:** a client has facilities, each outlined on the map by its vertices; inside, its warehouses, also outlined; inside each warehouse, aisles, racks, shelves, pallets and floor areas with their levels and capacity.
  * **Locations:** every place that holds products has a readable code (`A1P3R5N2`) and a fixed label id for its QR and barcode.
  * **VENDER:** receipts (initial load and incoming goods) and dispatch orders arrive by API, identified only by client and city; the warehouse places and picks them on the plan and VENDER is told when each one was processed.

-----

## 🛠️ Technologies

  * **Language:** Python 3.14 🐍
  * **Web Framework:** FastAPI ✨
  * **ASGI Server:** Uvicorn 🚀
  * **Database:** PostgreSQL (shared RDS instance, own database `wms` and user; SQLAlchemy). One transaction per request (`GET_DB_TRANSACTION`). Tables are created on startup (`create_all` in the lifespan).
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
| `GET` | `/v1/wms/facilities` | The client's facilities, each with its ground and measures |
| `POST` | `/v1/wms/facilities` | Register a facility with its closed ground (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}` | One facility |
| `PUT` | `/v1/wms/facilities/{facility_id}` | Correct a facility or reshape its ground; every warehouse must still fit (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}/warehouses` | Its active warehouses, with code, walls and measures |
| `POST` | `/v1/wms/facilities/{facility_id}/warehouses` | Add a warehouse inside the ground, sharing no floor (ADMIN, MANAGER) |
| `PUT` | `/v1/wms/warehouses/{warehouse_id}` | Rename, change the height of or reshape a warehouse (ADMIN, MANAGER) |
| `DELETE` | `/v1/wms/warehouses/{warehouse_id}` | Take a warehouse off the plan; its number is never reused (ADMIN, MANAGER) |
| `GET` | `/v1/wms/facilities/{facility_id}/layout-versions` | The saved versions of the plan, latest first |

Outlines are vertices in order (`lat`, `lng`), at least three, closed implicitly. Surface, perimeter, sides and the box that holds an outline are computed on every answer, never stored (`services/wms_geometry.py`, the same rules as `portal/wms/js/geo.js`). A warehouse may lean on the ground's border or share a wall with another warehouse, never floor.

-----

## 🗄️ Tables

| Table | Holds |
| :--- | :--- |
| `wms_parameters` | The service's business values (`docs/parametros.md`) |
| `wms_facilities` | A client's site: data, coordinates, city (VENDER routes by city) |
| `wms_facility_vertices` | The vertices of its ground, in order |
| `wms_warehouses` | A warehouse of a facility: number (code `A<n>`), name, height; inactive when removed |
| `wms_warehouse_vertices` | The vertices of its walls, in order |
| `wms_layout_versions` | One save of a facility's plan: number, note, who, when |
| `wms_layout_changes` | Each change of a version: entity, action, code before and after |
| `wms_version_warehouses`, `wms_version_warehouse_vertices` | The warehouses as they were in a version; the model's only redundancy, on purpose: the history is what the plan was then |

-----

## ⚙️ Configuration

`.env` keeps only configuration (CLAUDE.md §5): `HOST`, `PORT`, `APP_ENV`, `SECRET_KEY`, `ALGORITHM`, `TARGET_TIMEZONE`, `API_URL`, `REQUEST_TIMEOUT_SECONDS` and the database settings (`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DATABASE`, `DB_DIALECT`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_SSLMODE`).

-----

## 🧪 Tests

```bash
cd services/wms && python -m pytest -q
```

The tests run on an in-memory SQLite database (`tests/__init__.py`): no PostgreSQL and no network.
