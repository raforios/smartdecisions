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

-----

## 🗄️ Tables

| Table | Holds |
| :--- | :--- |
| `wms_parameters` | The service's business values (`docs/parametros.md`) |

-----

## ⚙️ Configuration

`.env` keeps only configuration (CLAUDE.md §5): `HOST`, `PORT`, `APP_ENV`, `SECRET_KEY`, `ALGORITHM`, `TARGET_TIMEZONE`, `API_URL`, `REQUEST_TIMEOUT_SECONDS` and the database settings (`DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DATABASE`, `DB_DIALECT`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_SSLMODE`).

-----

## 🧪 Tests

```bash
cd services/wms && python -m pytest -q
```

The tests run on an in-memory SQLite database (`tests/__init__.py`): no PostgreSQL and no network.
