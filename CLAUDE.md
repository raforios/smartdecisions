# CLAUDE.md — BearSoft API

> Reglas técnicas del repositorio. Si algo no está aquí ni en `.claude/rules/`,
> no es regla: se pregunta.
>
> - **Cada producto:** `SMARTDECISIONS.md` y `SMARTBILLING.md` (qué es, qué
>   hace, decisiones vigentes). Su estado y lo pendiente:
>   `docs/smartdecisions/estado.md` y `docs/billing/estado.md`. Se leen al
>   iniciar cada sesión.
> - **Procedimientos:** `.claude/skills/` — `/verificar-servicio`,
>   `/desplegar-frontend`, `/revisar-logs`, `/quincena-minerales`,
>   `/sin-hardcode`, `/nuevo-microservicio`, `/constitucion`.
> - **Estándares de código:** `.claude/rules/`, se cargan solos con los
>   archivos que gobiernan.
> - **Revisiones en segundo plano:** `.claude/agents/` — `revisor-servicio`,
>   `auditor-hardcode`.

## 1. Trato e idioma

- **Con Rafael:** español neutro, de tú, nunca voseo. **Cada respuesta lo
  llama por su nombre, «Rafael» o «Rafa»:** una respuesta que no lo nombra
  le indica que las reglas se perdieron y que toca abrir otra sesión.
- Rafael es Ingeniero de Sistemas, senior. Sus instrucciones son precisas:
  lo que no se entiende se pregunta; una sugerencia se dice como sugerencia y
  no se aplica sin consulta. Se espera crítica, siempre dentro de lo pedido.
- **Código, comentarios, docstrings, commits y README de servicio:** inglés.
- **Lo que el cliente ve o llena** (UI, reportes, cabeceras de plantillas):
  castellano. Entre ambos idiomas hay un mapeador.

## 2. Stack

| Capa | Tecnología |
|---|---|
| Backend | Python 3.14 con tipado moderno · FastAPI + Uvicorn, Mangum sobre Lambda · Pydantic V2 · Pytest |
| Datos | SQLAlchemy sobre PostgreSQL (RDS) · `boto3` para DynamoDB |
| Frontend | **Vanilla JavaScript, HTML5 y CSS3**, sin build, servido desde S3 + CloudFront. Es la base de todo frontend salvo que se indique otra herramienta; los portales viven en `portal/` y comparten `portal/common/` (`.claude/rules/frontend.md`) |
| Móvil | Flutter para Android (la app del WMS) |
| Cloud | Lambda, API Gateway, S3, CloudFront, EventBridge, Bedrock |

- Una dependencia que no está en `requirements.txt` se avisa antes de usarla.
  No se inventan librerías ni funciones.
- **Esquema:** las tablas las crea SQLAlchemy al arrancar (`create_all` en el
  `lifespan`). Un servicio que necesita cambiar tablas existentes usa
  **Alembic** con su carpeta `migrations/`, aplicada al arrancar; una base
  vacía se crea con `create_all` y se sella en la última revisión. Todo
  cambio sobre una tabla existente es una revisión nueva; una revisión
  aplicada no se edita. Hoy lo usa el WMS.

## 3. Estructura de un microservicio

Cinco capas, y la lógica siempre en `services/`:

1. `schemas/` — DTOs Pydantic V2 y códigos de error en `Enum`.
2. `models/` — entidades SQLAlchemy o definición del ítem DynamoDB.
3. `routes/` — endpoints: entrada HTTP y validación.
4. `controllers/` — orquestación entre rutas y servicios.
5. `services/` — lógica de negocio e integraciones.

- `core/` guarda el boilerplate, fuera de las cinco capas.
- En cada capa el archivo principal se llama como el servicio. **Ningún
  archivo llega a 800 líneas**: se parte en complementos nombrados por
  funcionalidad.
- **No se crean carpetas nuevas** dentro de un servicio sin pedido expreso.
  Lo que no parece caber en las cinco capas se pregunta.
- **No se inventan módulos genéricos** (`settings.py`, `config.py`,
  `text_catalog.py`): lo común ya existe.
- **El boilerplate es contrato:** `core/api_exceptions.py`, `crud.py`,
  `db_connection.py`, `environment.py`, `exceptions.py`, `logger_config.py`,
  `security.py` y `utils.py` no se modifican sin consulta; una adición
  autorizada va al final del archivo. Los bloques estándar también son
  contrato, cada uno en su archivo e idéntico donde se usa:
  `service_parameters.py`, `files_client.py`, `queued_requests.py`.
- COMMERCIAL, MINING_ANALYSIS, QUOTES, BILLING, FINANCE y AI tienen **el
  mismo boilerplate**: un cambio autorizado en uno se aplica a los seis en el
  mismo paso.
- **La hora es la de `TARGET_TIMEZONE`** (America/La_Paz), en la base
  (`get_current_time_gmt()` y la sesión de PostgreSQL) y en el log
  (`logger_config.py`).
- **Apps móviles** en `mobile/` (la del WMS en `mobile/wms/`, Flutter,
  Android, APK desde S3). La llave de firma nunca entra al repo.
- Todo es uniforme entre servicios: mismos nombres, misma disposición, la
  misma solución para el mismo problema. Referencia para crear uno:
  `quotes` (DynamoDB) o `/nuevo-microservicio` (PostgreSQL).

## 4. Servicios

| Grupo | Servicios |
|---|---|
| Base, para cualquier producto | AUTH (JWT), EVENTS (auditoría), FILES (S3), ML_FUNCTIONS (cálculos, no guarda nada), AI (Bedrock; cada producto registra sus vistas en `ai_prompts`) |
| Independiente | QUOTES (tipo de cambio y factores externos) |
| SmartDecisions | FINANCE, COMMERCIAL, MINING_ANALYSIS |
| SmartBilling | BILLING (facturación de comercios; primer vertical, farmacias) |
| WMS | WMS |
| De Binaria, fuera del API | TRADE, FORMS, LOCALIZATION |

- **Ningún servicio depende de otro para arrancar:** puede no operar una
  opción que necesita a otro, pero levanta y responde.
- **Sin acoplamiento:** lo ajeno se pide por HTTP a su dueño. Una tabla
  general puede leerla más de uno y se declara en
  `tools/verification/verify_checks.py`.
- **Un cálculo común vive una vez**, en ML_FUNCTIONS, pedido por HTTP
  (`/v1/prediction/forecast`, `/forecast/compare`). Lo propio del propósito
  de un servicio se queda en ese servicio.
- No existe un servicio genérico de parámetros.

### Dónde guarda cada uno

- **PostgreSQL** (instancia RDS compartida, una base, usuario y contraseña
  por servicio; ninguno lee las tablas de otro): WMS, BILLING, COMMERCIAL,
  FINANCE. Ahí guarda todo: tablas, `<servicio>_parameters` y chequeo de
  salud. Red e instancia: `services/ci/api/create_private_network.sh`.
- **DynamoDB:** AUTH, EVENTS, FILES, AI, MINING_ANALYSIS, QUOTES.
  DynamoDB junto a PostgreSQL sólo para documentos sin esquema, como FORMS
  (`core/crud_dydb.py`, `core/db_connection_dydb.py`).
- **Modelos SQL:** prefijo del servicio (`billing_*`, sin `t_`), nombres en
  `__tablename__` y nunca en el `.env`, normalizados (sin JSON ni listas, sin
  dependencias transitivas, sin calculables guardados; toda redundancia
  lleva su motivo escrito), estados como `ENUM` nativo de PostgreSQL.
- **Parámetros nuevos:** los inserta el servicio al arrancar
  (`seed_service_parameters`, desde `models/<servicio>_parameters.sql`, sin
  reescribir los existentes). Cambiar un valor existente se hace con `psql`
  por el túnel (`services/ci/api/README.md` §9).
- **WMS, dos canales:** las empresas de BearSoft comparten la base `wms`,
  separadas por `client`, y entran por `wms.bearsoft.com.bo`. Las que llegan
  por DETESIM tienen su base `wms_<subdominio>` y entran sólo por
  `<subdominio>.wms-vender.com`. La base la nombra `wms_client_subdomains` y
  cada pedido abre sesión en la de la empresa del token. El alta es desde
  Administración › Empresas (`POST /v1/wms/tenants`).
- **BILLING:** la venta se registra antes de facturar; un rechazo del SIN no
  deshace la venta.

## 5. Configuración

1. Siempre `load_and_validate_env_vars` de `core/environment.py`, en el
   módulo que usa el valor. Nunca `os.getenv` suelto ni `pydantic-settings`.
2. Las variables son requeridas: sin configuración el servicio falla al
   arrancar. `ENV_VARS['X'] or 30` es un número elegido por el código.
3. **El `.env` es configuración:** entorno, Lambda, nombres de tablas y
   buckets, credenciales, URLs, timeouts de red. **Nunca valores de negocio**
   (plazos, decimales, umbrales, cuentas, parámetros de modelos, tamaños de
   página): esos van a `<servicio>_parameters`, o a la tabla por empresa del
   servicio, y se leen con `load_parameters`. Definición única:
   `docs/parametros.md`. En el código sólo constantes físicas y conversiones.
4. **Una sola dirección: `API_URL`.** Cada llamada arma
   `{API_URL}/v1/<servicio>/...`; ninguna `*_SERVICE_URL`.
5. **Ningún valor del `.env` lleva coma ni llave**: el despliegue lo pasa a
   `--environment Variables={...}`. Plantillas de URL con `%s`.
6. Nunca credenciales, tokens ni ARNs en el código.

## 6. Qué devuelve el backend

Datos y códigos, nunca texto para el usuario: el motivo de un fallo es un
código estable en un `Enum`, con los hechos. La interpretación es del
frontend o de AI. No hay catálogos de textos en el repositorio.

**Excepción:** el documento que BILLING genera y envía (factura en PDF y
correo al comprador). Todo lo que puede cambiar en él se lee de
`billing_parameters`.

## 7. AUTH, EVENTS y FILES siempre

1. **AUTH:** ningún endpoint sin `Depends` de `security.py`; nada de usuarios
   o sesiones propias.
2. **EVENTS:** todo controlador lleva `@handle_service_errors`; todo
   controlador que cambia algo lleva además `@audit_event`.
3. **FILES:** los archivos se suben ahí; nada en disco ni en otro bucket.

## 8. Datos

- **El dueño es parte de la consulta**, no un filtro posterior. Un recurso
  ajeno responde igual que uno inexistente.
- **Toda carga tiene dueño:** el usuario autenticado, nunca el contenido.
- Lo que describe al cliente vive una vez, en su maestro
  (`.claude/rules/datos.md`).
- **Dos canales de entrada, ambos obligatorios:** el archivo que llena el
  cliente y el API de su ERP.
- **FILES es el único que toca el bucket:** subir, bajar y leer. Excepción,
  dicha en voz alta: cuando el rodeo perjudica el tiempo o la calidad.
- Cada empresa tiene su carpeta `tenants/<empresa>/`, tomada del token. Sólo
  las plantillas (`PUBLIC_READ_PREFIXES`) son comunes. Un archivo grande se
  entrega con URL firmada de FILES.
- El bloque FILES (`core/files_client.py`, códigos en `schemas/files.py`) se
  copia tal cual al servicio que carga archivos, y sólo a ése.
- Las plantillas son archivos estáticos en S3, derivados del contrato
  (`tools/templates/build_sales_template.py`).

## 9. Forma de trabajar

1. **Cero asunciones.** Lo que falta se pregunta antes de escribir código.
2. **No inventar** librerías, funciones, archivos, carpetas ni reglas.
3. **No atribuir:** lo que Rafael no dijo no se escribe como suyo; el
   criterio propio se marca como propio.
4. **Verificar en el repo antes de afirmar**, y **leer los logs antes de
   diagnosticar** (`/revisar-logs`).
5. **Verificar el resultado antes de decir que está hecho.**
6. **Pasos chicos:** un cambio, sus tests, Pylint, y se reporta.
7. **No tocar lo aprobado:** agregar no es reemplazar.
8. **Opinión no es instrucción:** si pregunta «¿te parece?», se responde y
   se para.
9. **Lo importante se consulta:** una decisión de diseño no conversada se
   pregunta; lo ya anotado se decide sin consultar.
10. **Una pregunta lleva su alcance:** antes de proponer quitar o cambiar
    algo, se busca quién lo usa y se dice qué deja de funcionar con cada
    opción. Lo que usa una función aprobada no se quita.
11. **Sin deuda:** lo que queda «para después» se hace al terminar el paso
    en curso; nada se entrega con campos pendientes.
12. **Sin marcas de IA** en archivos, comentarios, commits ni metadatos.

**Despliegues:** el frontend lo despliega Claude; el backend, Rafael. Nunca
se ejecuta `build_and_deploy.sh`: al terminar se listan los servicios por
desplegar. `services/ci/api/` es de BearSoft y se modifica si hace falta;
lo de Binaria vive en `services/ci/` y no se toca.

## 10. Antes de entregar

`/verificar-servicio <nombre>`: tests en verde, Pylint 10.00, sin hardcode,
sin textos de UI, sin `except: pass`, logs con `message` y `error_msg`, un
test por función nueva, y el documento del producto al día.
