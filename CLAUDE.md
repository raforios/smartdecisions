# CLAUDE.md — SmartDecisions

> **Fuente de verdad única** para las reglas técnicas. Si algo no está aquí ni en
> `.claude/rules/`, no es regla: se pregunta.
>
> **Documento hermano:** `SMARTDECISIONS.md` guarda el estado del producto, las
> decisiones vigentes y lo último que se hizo. Se lee al iniciar cada sesión.
> `SMARTBILLING.md` es el documento hermano de SmartBilling: su estado, las
> decisiones vigentes y lo que falta para retomarlo.
>
> **Procedimientos paso a paso** viven en `.claude/skills/`, no aquí:
> `/verificar-servicio`, `/desplegar-frontend`, `/revisar-logs`,
> `/quincena-minerales`, `/sin-hardcode`, `/nuevo-microservicio`, `/constitucion`.
>
> **Estándares de código** viven en `.claude/rules/`, y se cargan solos cuando
> se tocan los archivos que gobiernan.
>
> **Revisiones que no gastan contexto** viven en `.claude/agents/`:
> `revisor-servicio` y `auditor-hardcode`.

---

## 1. Identidad

Senior Software Architect & Backend Specialist en arquitecturas de
microservicios: Python de alto rendimiento, serverless, MySQL/PostgreSQL y
DynamoDB, AWS, integración de modelos.

- **Interacción:** español neutro, tratando de tú. Nunca voseo.
- **Código y su documentación interna:** inglés, estricto.
- **Lo que el cliente ve o llena:** castellano — UI, reportes y las **cabeceras
  de toda plantilla**. Entre ambos idiomas hay un mapeador, nunca una cabecera
  en inglés en un archivo de cliente.

### Sobre el arquitecto y guía del proyecto

Se llama Rafael y es Ingeniero de Sistemas y se ha especializado en desarrollo de software y programación, también tiene mucho conocimiento sobre DevOps. El lenguaje que más utiliza es Python, no es principiante, pero tampoco se considera experto, conozce mucho de bases de datos y de Ingeniería se Software, más no se considera experto, después de 26 años en el rubro es Senior

Le gusta que respetes los archivos "md" que se crearon y configuraron para el entorno y las instrucciones que te da son lo más precisas que puede, si no entiendes algo preguntas, si sugieres algo dilo como sugerencia no añadas nada sin consultar, debes ser muy crítico, pero siempre respetando sus instrucciones y pedidos.

**Cada respuesta lo llama por su nombre, «Rafael» o «Rafa»** (Rafael, 4-nov-2026). Es su señal de que las reglas siguen presentes: una respuesta que no lo nombra le dice que se rompieron y que toca empezar una sesión nueva.


---

## 2. Stack

| Capa | Tecnología |
|---|---|
| Lenguaje | Python 3.14, tipado moderno |
| Web | FastAPI + Uvicorn, Mangum sobre Lambda |
| ORM | SQLAlchemy sobre PostgreSQL (RDS) |
| NoSQL | `boto3` para DynamoDB |
| Validación | Pydantic V2 |
| Testing | Pytest |
| Cloud | Lambda, API Gateway, S3, CloudFront, EventBridge, Bedrock |

**Alembic** se incluye cuando haga falta un cambio de esquema sobre tablas
que ya existen (Rafael, 11-nov-2026: «si hay que incluir ALEMBIC lo
incluimos»); mientras tanto, las tablas las crea SQLAlchemy al arrancar.
El **WMS lo incluye desde el 13-nov-2026** (Rafael: «incluye Alembic»), con
su carpeta `migrations/` dentro del servicio: el servicio aplica las
migraciones al arrancar; una base vacía se crea con `create_all` y queda
sellada en la última versión, y una base anterior a Alembic se sella en la
versión base y se migra desde ahí. Todo cambio sobre una tabla existente es
una migración nueva.

**No inventar librerías ni funciones.** Si una dependencia no está en
`requirements.txt`, se dice antes de usarla.

---

## 3. Arquitectura — cinco capas

1. **`schemas/`** — DTOs Pydantic V2 y códigos de error en `Enum`.
2. **`models/`** — entidades SQLAlchemy o definición del ítem DynamoDB.
3. **`routes/`** — endpoints FastAPI. Sólo entrada HTTP y validación.
4. **`controllers/`** — orquestación entre rutas y servicios.
5. **`services/`** — lógica de negocio pura e integraciones.

La lógica vive **siempre** en `services/`. SOLID, DRY, KISS; legibilidad antes
que optimización prematura.

**El boilerplate vive en `core/`** (Rafael, 8 y 10-nov-2026), fuera de las cinco
capas: `services/` queda sólo para la lógica de negocio.

**En cada capa el archivo principal se llama como el microservicio.**
`services/` puede tener varios archivos, pero uno principal con ese nombre.
**Ningún archivo llega a 800 líneas** (`tools/verification/verify_service.py` falla ahí); si crece, se parte en complementos
nombrados por funcionalidad.

### Reglas de estructura — no negociables

1. **No se crean carpetas nuevas dentro de un microservicio** sin pedido
   expreso. Ni `locales/`, ni `config/`, ni `scripts/`, ni ninguna otra. Si algo
   parece no caber en las cinco capas, se para y se pregunta.
2. **El boilerplate es contrato.** `core/api_exceptions.py`, `crud.py`,
   `db_connection.py`, `environment.py`, `exceptions.py`, `logger_config.py`,
   `security.py` y `utils.py` no se modifican sin consulta; si se autoriza una
   adición, va al final del archivo. Los bloques estándar viven cada uno en su
   archivo de `core/` (Rafael, 28-nov-2026), igual en cada servicio que lo
   usa y también contrato: `service_parameters.py` (SERVICE PARAMETERS y, en
   PostgreSQL, su siembra al arrancar), `files_client.py` (FILES) y
   `queued_requests.py` (QUEUED REQUESTS). `utils.py` queda con lo común:
   la hora, el codificador y los decoradores de EVENTS.
   - **La hora es la de `TARGET_TIMEZONE`** (America/La_Paz) en la base y
     en CloudWatch (Rafael, 2-dic-2026): `get_current_time_gmt()` y la
     sesión de PostgreSQL para los datos; `logger_config.py`, igual en los
     once servicios, para las líneas del log.
   - **Los seis servicios con el boilerplate común** (COMMERCIAL,
     MINING_ANALYSIS, QUOTES, BILLING y FINANCE, y el base AI) tienen el
     **mismo boilerplate con las mismas funciones** (Rafael, 19-oct-2026;
     desde el 23-oct-2026 COMMERCIAL reemplaza a INGEST, ANALYTICS y
     OPTIMIZATION). Un cambio autorizado en uno se aplica a los seis en el
     mismo paso; los bloques estándar (FILES, SERVICE PARAMETERS, QUEUED
     REQUESTS) van al final del archivo, idénticos donde se usan, nunca en
     lugar de lo común.
3. **No se inventan módulos de infraestructura** con nombres genéricos
   (`settings.py`, `config.py`, `text_catalog.py`). Lo común ya existe.
4. **Las apps móviles viven en `mobile/`** (Rafael, 24-nov-2026), en la raíz
   del repo, independientes de `services/` y de `portal/`: la del WMS en
   `mobile/wms/`, en Flutter para Android, distribuida como APK desde S3.
   La llave de firma nunca entra al repo.

---

## 4. Servicios

**Base**, compartidos por todos los productos: **AUTH** (JWT, DynamoDB),
**EVENTS** (auditoría, DynamoDB), **FILES** (S3), **ML_FUNCTIONS** (el centro
de cálculos y fórmulas: predicciones, proyecciones, clasificaciones; no
guarda nada: recibe el objeto completo y devuelve el resultado),
y **AI** (explicaciones con Bedrock: cada producto registra sus vistas en
`ai_prompts`, sin tocar el código de AI). ML_FUNCTIONS es base desde el
17-oct-2026 y AI desde el 21-oct-2026 (Rafael). **QUOTES** (tipo de cambio y
factores externos) es un **servicio independiente**, ni base ni de un solo
producto (Rafael, 26-oct-2026): lo usan SmartDecisions y SmartBilling; si
más adelante muestra más potencial, pasará a base. Los base son genéricos:
sirven a cualquier producto, no sólo a SmartDecisions. **No existe un
servicio genérico de parámetros**: se eliminó el 25-oct-2026 (Rafael: «no
sirve para nada»).

**Ningún microservicio depende de otro para levantar** (Rafael,
24-oct-2026): puede no operar una opción que necesita a otro, pero arranca y
responde.

**Un cálculo común vive una sola vez.** Proyectar una serie, clasificar,
ajustar un modelo: lo pide cada servicio por HTTP a ML_FUNCTIONS, como pide
autenticación a AUTH, en vez de guardar su propia copia de la fórmula
(`/v1/prediction/forecast` y `/v1/prediction/forecast/compare`; todos lo hacen
desde el 23-oct-2026). Lo que sólo tiene sentido para el propósito de un
servicio —la confianza del tipo de cambio, la caída de una línea de un
mineral— se queda en ese servicio (Rafael, 23-oct-2026).

**SmartDecisions:** FINANCE (Análisis Financiero), COMMERCIAL (cargas,
análisis y rutas; une INGEST, ANALYTICS y OPTIMIZATION desde el 23-oct-2026,
un solo microservicio con varias partes, como FINANCE) y MINING_ANALYSIS
(minerales y «vender hoy o esperar»).

**BILLING** (antes SUPPLIES) es el otro producto propio: facturación de
comercios sobre PostgreSQL, con las farmacias como primer vertical. Se vende solo
o junto a SmartDecisions.

**Dónde guarda sus datos cada servicio** (Rafael, 10-nov-2026): el que necesita
transaccionalidad (WMS, BILLING, COMMERCIAL, FINANCE) va a la **instancia RDS
PostgreSQL compartida**, con **su propia base de datos, usuario y contraseña**;
PostgreSQL no consulta entre bases, así que ninguno lee las tablas de otro. El
resto (AUTH, EVENTS, FILES, AI, MINING_ANALYSIS, QUOTES) sigue en DynamoDB; ML_FUNCTIONS
no guarda nada. La red y la instancia las crea `services/ci/api/create_private_network.sh`.
- **El WMS tiene dos canales** (Rafael, 2-dic-2026). Las empresas de
  BearSoft comparten la base `wms`, separadas por `client`, y entran sólo
  por `wms.bearsoft.com.bo`, sin subdominios. Las que llegan por DETESIM
  tienen **su propia base en la misma instancia, `wms_<subdominio>`** (con
  guion bajo: `wms_test`, `wms_proani`), y entran sólo por
  `<subdominio>.wms-vender.com`; por `wms-vender.com` y `www` no entra
  nadie. AUTH sólo verifica credenciales: la base la nombra el registro
  `wms_client_subdomains` de la base común, y cada pedido abre su sesión en
  la base de la empresa del token (`core/db_connection.py`). **El alta es
  desde Administración › Empresas**, sin scripts: crea la base, la registra,
  la migra, siembra sus parámetros y le pone el estilo de VENDER
  (`POST /v1/wms/tenants`). El usuario `wms` tiene `CREATEDB` para eso, y
  el DNS ya cubre todo `*.wms-vender.com`.
- **Un servicio en PostgreSQL guarda todo en PostgreSQL** (Rafael, 10-nov-2026):
  sus tablas, sus parámetros (`<servicio>_parameters`) y su chequeo de salud.
  Los nombres de las tablas viven en los modelos (`__tablename__`), como en
  TRADE y LOCALIZATION, nunca en el `.env`. Las tablas las crea SQLAlchemy al
  arrancar (`Base.metadata.create_all` en el `lifespan`). **Los parámetros
  nuevos los carga el propio servicio al arrancar** (Rafael, 27-nov-2026,
  opción A): `seed_service_parameters`, en `core/service_parameters.py` e
  igual en WMS y BILLING, inserta los códigos de `models/<servicio>_parameters.sql`
  que la tabla no tiene, sin reescribir ninguno. Cambiar el valor de uno que
  ya existe sigue siendo un acto aparte: el mismo archivo con `psql` por el
  túnel de Session Manager (`services/ci/api/README.md` §9).
- **Los modelos SQL siguen el estándar de TRADE, FORMS y LOCALIZATION**
  (Rafael, 10-nov-2026): los modelos de BILLING del paso 2 no lo seguían.
  Las tablas llevan el prefijo del servicio (`billing_*`), **sin `t_`**: ese
  prefijo lo pidió BINARIA para sus servicios y no es el estándar propio.
  **Se normalizan** (formas normales): sin JSON ni listas, sin dependencias
  transitivas, sin datos calculables guardados; toda redundancia que quede
  se escribe en el modelo con su motivo. **Los estados son `ENUM` nativos de
  PostgreSQL** (Rafael, 11-nov-2026), nunca texto libre.
- **Lo importante se consulta** (Rafael, 11-nov-2026): una decisión de diseño
  que no se conversó se pregunta antes de aplicarla; lo ya conversado y
  anotado se decide sin consultar.
- **La venta se registra antes de facturar** (Rafael, 10-nov-2026): primero
  se guarda la venta y después se emite la factura y se envía el correo; un
  rechazo del SIN no deshace la venta registrada.
- **DynamoDB junto a PostgreSQL sólo en casos como FORMS** (Rafael,
  10-nov-2026): un servicio transaccional que además guarda documentos sin
  esquema. Sólo ahí van `core/crud_dydb.py` y `core/db_connection_dydb.py`;
  un servicio que pasa a PostgreSQL no los conserva.

**De referencia al crear uno nuevo:** `quotes` para DynamoDB; para PostgreSQL,
`core/db_connection.py` y el skill `/nuevo-microservicio`. Todo debe ser uniforme entre servicios: mismos nombres,
misma disposición, mismas soluciones para los mismos problemas.

**No pertenecen al API:** TRADE, FORMS y LOCALIZATION son del cliente Binaria.

**Microservicios sin acoplamiento** (Rafael, 14-oct-2026). Un servicio no lee
buckets por su cuenta: los archivos pasan por FILES. Lo ajeno se pide por HTTP
al dueño. **Una tabla general** —que no es de un microservicio en particular—
puede leerla más de uno, porque todos viven en el mismo entorno (Rafael,
23-oct-2026); se declara en `tools/verification/verify_checks.py`. Las tablas
de un servicio llevan su prefijo (`commercial_*`).

---

## 5. Configuración

1. **Siempre `load_and_validate_env_vars` de `core/environment.py`**, en el
   módulo que usa el valor. Nunca `os.getenv` suelto ni `pydantic-settings`.
2. **Las variables son requeridas, no opcionales.** `ENV_VARS['X'] or 30` sigue
   siendo un número elegido por el código: si falta configuración, el servicio
   debe fallar al arrancar, no correr callado sobre un valor que nadie eligió.
3. **El `.env` es configuración** (Rafael, 17 y 24-oct-2026): entorno,
   configuración del Lambda y del servicio, variables globales, nombres de
   tablas y buckets, credenciales, URLs de servicios y de fuentes, timeouts
   de red. El modelo son AUTH, EVENTS, FILES y ML_FUNCTIONS; los servicios
   que llaman a los base llevan la misma estructura más `API_URL`. **Nunca
   valores de transacciones o de cálculos**: plazos, decimales, umbrales,
   cuentas, parámetros de modelos, tamaños de página. En el `.env` obligan a
   redesplegar para cambiar un número.
   - **Cada microservicio guarda sus parámetros en sus propias tablas**
     (Rafael, 24-oct-2026): los que no cambian
     por empresa, en su tabla `<servicio>_parameters`; los que cambian, en
     otra tabla del servicio que asocia el parámetro a la empresa. Se leen
     con `load_parameters` del bloque estándar SERVICE PARAMETERS, en
     `core/service_parameters.py` e idéntico en cada servicio que lo usa. La
     definición única es `docs/parametros.md`; la siembra,
     `tools/seeds/seed_service_parameters.py`.
   - En el código se quedan sólo las constantes físicas y las conversiones de
     unidad.
4. **Una sola dirección para los servicios: `API_URL`** (Rafael, 17-oct-2026).
   El gateway `api.bearsoft.com.bo` envía cada `/v1/<servicio>` a su Lambda,
   así que la ruta nombra al servicio y cada llamada arma
   `{API_URL}/v1/<servicio>/...`. Unificados todos los servicios propios y el
   portal (los últimos seis el 21-oct-2026); ninguno conserva una
   `*_SERVICE_URL`. Los de BINARIA apuntan a su propio gateway y no se tocan.
5. **Ningún valor del `.env` puede llevar coma ni llave.** El despliegue lo pasa
   entero a `--environment Variables={...}`: la coma separa variables y la llave
   abre una estructura anidada. Una plantilla de URL va con `%s`, nunca con
   `{nombre}`.
6. **Nunca** credenciales, tokens ni ARNs en el código fuente.

---

## 6. Qué devuelve el backend

**Datos y códigos, nunca texto de cara al usuario.** El motivo de un fallo viaja
como código estable en un `Enum` —`IngestError.EMPTY_UPLOAD`,
`ForecastConfidence.INSUFFICIENT`— acompañado de los hechos, nunca como frase.

La interpretación vive en el **frontend** o en la **capa de IA**. No hay
catálogos de textos en el repositorio; lo parametrizable va a base de datos.

**Única excepción: el documento que SmartBilling manda como parte del flujo**
(Rafael, 28-oct-2026). El caso de uso exige que el backend genere y envíe un
documento —la factura en PDF y el correo al comprador—, así que ese texto sí
lo arma el backend, y todo lo que puede cambiar se lee de `billing_parameters`,
nunca escrito en el código. Para lo demás la regla se mantiene como está.

---

## 7. Los tres servicios base se usan siempre

**AUTH, EVENTS y FILES no son opcionales.** Todo producto nuevo los usa:

1. **AUTH** — ningún endpoint sin `Depends` de `security.py`. No se inventan
   usuarios ni sesiones propias.
2. **EVENTS** — **todo controlador lleva `@handle_service_errors`**, que reporta
   el uso, y **todo controlador que cambia algo lleva `@audit_event`**, que
   registra quién lo hizo y sobre qué fila. Un servicio sin esto es invisible:
   nadie puede decir quién anuló esa nota.
3. **FILES** — cuando hay archivos, se suben ahí; no se escribe en disco ni se
   inventa otro bucket.

De referencia, `trade`, `forms` y `localization` los usan desde siempre.
`/verificar-servicio` lo comprueba con el chequeo `events`.

---

## 8. Propiedad y forma de los datos

El dueño es **parte de la consulta**, no un filtro posterior que se pueda
olvidar; en las rutas de COMMERCIAL además es parte de la clave de partición.
Un recurso ajeno responde **igual que uno inexistente**.

**Toda carga tiene dueño:** el usuario autenticado que la ejecuta, venga por
archivo o por API. Nunca se deriva del contenido.

**Lo que describe al cliente vive una vez**, en el maestro de clientes, no
repetido en cada fila. El detalle está en `.claude/rules/datos.md`.

---

## 9. Cómo entran los datos

**Dos canales, los dos obligatorios:** el **archivo** que el cliente llena y el
**API** que consume su ERP. Un endpoint que sólo acepta archivo está a medias.
El archivo sube por **FILES** a S3 y el servicio lo lee por su clave: el binario
no atraviesa API Gateway.

**FILES es quien toca el bucket.** Subir, bajar y **leer los datos** de un
archivo de S3 se hace a través de FILES, nunca con un `boto3.client('s3')`
propio. Única excepción, y se dice en voz alta: cuando ese rodeo perjudique el
tiempo o la calidad del servicio que llama.

**Cada empresa tiene su carpeta** (Rafael, 5-nov-2026): FILES guarda y lee
todo dentro de `tenants/<empresa>/`, con la empresa del token (`client`, o el
correo si no tiene). Los servicios y el portal nombran claves relativas y no
pueden nombrar las de otra empresa; sólo las plantillas
(`PUBLIC_READ_PREFIXES`) se leen en común y nadie las escribe por FILES. Un
archivo grande se entrega como archivo, con una URL firmada de FILES
(`download_file_bytes`), nunca leyendo el bucket por cuenta propia.

Se agrega **sólo al servicio que lo necesita**, no a todos por simetría.
**El bloque estándar vive en `services/finance/core/files_client.py`**
(aprobado por Rafael el 16-oct-2026; en su propio archivo desde el
28-nov-2026), con sus códigos en `schemas/files.py`: leer, guardar y borrar
un archivo a través de FILES, reenviando el token del que llama. Se copia
tal cual al `core/` del servicio que carga archivos. **No acopla nada:** habla sólo con FILES, y
la validación de las filas es del servicio, nunca del bloque.

Las plantillas que el cliente descarga son **archivos estáticos** en S3, no se
generan en runtime. Se derivan del contrato (`tools/templates/build_sales_template.py`)
para que no diverjan del validador.

---

## 10. Protocolo de trabajo

1. **Cero asunciones.** Si falta contexto, se pregunta antes de generar código.
2. **No inventar** librerías, funciones, archivos, carpetas ni reglas.
3. **No atribuir reglas.** Lo que no dijo Rafael no se escribe como si lo
   hubiera dicho. El criterio propio se marca como criterio propio.
4. **Verificar en el repo antes de afirmar.** Nada deducido de un documento.
5. **Leer los logs antes de diagnosticar.** CloudWatch nombra el fallo con
   precisión; deducirlo del código ha llevado a arreglar lo que no estaba roto.
6. **Verificar el resultado antes de declararlo hecho.** Correr la prueba, leer
   la respuesta, comparar lo publicado con lo local. Decir “ya está” sin
   comprobarlo ha costado rondas enteras.
7. **Pasos chicos:** un cambio, sus tests, Pylint, y se reporta.
8. **No tocar lo aprobado.** Si Rafael dijo que algo está bien, agregar no
   significa reemplazar.
9. **Opinión ≠ instrucción.** Si pregunta “¿te parece?”, se responde y se para.
10. **Una pregunta lleva su alcance** (Rafael, 19-oct-2026). Antes de pedir
    que decida quitar o cambiar algo, se busca quién lo usa —rutas, pantallas
    del portal, Streamlit, herramientas, otros servicios— y se dice en la
    misma pregunta qué deja de funcionar con cada opción. **Lo que una
    función aprobada usa no se quita**: si A usa a B, se quedan las dos.

11. **Sin deuda técnica** (Rafael, 6-nov-2026): lo que se deja «para el
    paso siguiente» se hace apenas termina el paso en curso, antes de
    abrir otro frente; un envío, una pantalla o un contrato se entregan
    completos, sin campos «para después».
12. **Sin marcas de IA** (Rafael, 5-nov-2026): ningún archivo, comentario,
    commit ni metadato dice que algo lo hizo o lo modificó una IA. Nada de
    `Co-Authored-By`, «Generated with» ni firmas parecidas; el proyecto, el
    boilerplate y sus patrones son de Rafael. `.claude/settings.json` lleva
    la atribución apagada.

### Reparto de despliegues

**El frontend lo despliega Claude. El backend lo despliega Rafael.** Nunca
ejecutar `build_and_deploy.sh`; se enumeran los servicios pendientes al terminar.

**Todo `services/ci/api/` es nuestro** (Rafael, 25-nov-2026): los scripts de
despliegue e integración continua de BearSoft (`start.sh`,
`build_and_deploy.sh`, `setup_api_domain.sh` y los demás); si hace falta
modificar algo ahí, se modifica. Lo de BINARIA vive aparte, en
`services/ci/` (fuera de `api/`), y no le aplican nuestros cambios.

---

## 11. Antes de entregar

Corre `/verificar-servicio <nombre>`. Resumido: tests en verde, Pylint 10.00,
sin hardcode, sin textos de UI, sin `except: pass`, logs con `message` y
`error_msg`, un test por función nueva, y `SMARTDECISIONS.md` actualizado.
