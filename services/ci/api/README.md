# Despliegue de la plataforma BearSoft en AWS

Esta carpeta despliega los microservicios de BearSoft (los servicios base, SmartDecisions y SmartBilling) como funciones **AWS Lambda** detrás de **API Gateway HTTP**, y los publica bajo un solo dominio: **`https://api.bearsoft.com.bo`**.

> Los microservicios de clientes (TRADE, FORMS, LOCALIZATION, CMS, MINING_SUMMIT) **no** se despliegan con esta guía. La carpeta `ci/` de arriba (con ALB, EC2 y RDS) es de BINARIA y tampoco se usa aquí.

---

## Índice

1. [Qué hay en esta carpeta](#1-qué-hay-en-esta-carpeta)
2. [Antes de empezar (una sola vez por computadora)](#2-antes-de-empezar-una-sola-vez-por-computadora)
3. [Caso A — Desplegar todo desde cero](#3-caso-a--desplegar-todo-desde-cero)
4. [Caso B — Desplegar uno o varios microservicios](#4-caso-b--desplegar-uno-o-varios-microservicios)
5. [Caso C — Cambios que NO necesitan reconstruir Docker](#5-caso-c--cambios-que-no-necesitan-reconstruir-docker)
6. [Cómo comprobar que un despliegue salió bien](#6-cómo-comprobar-que-un-despliegue-salió-bien)
7. [Problemas conocidos y cómo resolverlos](#7-problemas-conocidos-y-cómo-resolverlos)
8. [Referencia: el orden de despliegue y por qué](#8-referencia-el-orden-de-despliegue-y-por-qué)
9. [La base PostgreSQL compartida: cómo se armó y cómo se administra](#9-la-base-postgresql-compartida-cómo-se-armó-y-cómo-se-administra)

---

## 1. Qué hay en esta carpeta

| Archivo | Para qué sirve | ¿Lo ejecutas tú? |
|---|---|---|
| `start.sh` | **El punto de entrada.** Despliega todo, o una parte, en el orden correcto. | **Sí, casi siempre este.** |
| `build_and_deploy.sh` | Despliega **un** microservicio: construye el paquete en Docker, lo sube a S3, crea o actualiza el Lambda y su API Gateway. | Normalmente no: `start.sh` lo llama. |
| `Dockerfile.lambda` | La receta única del paquete de **todos** los Lambda: instala el `requirements.txt` del servicio sin compilar nada y arma el ZIP. Un servicio sólo trae su propio `Dockerfile` si necesita algo suyo. | No: `build_and_deploy.sh` la usa. La imagen se reconstruye en cada despliegue. |
| `Dockerfile.local` | La receta única para correr un servicio en un contenedor local (por ejemplo, desde un docker-compose). El modo de uso está en su encabezado. | Sólo para pruebas locales. |
| `create_dynamodb_tables.sh` | Crea las tablas DynamoDB que faltan. No borra ni modifica las que existen. | Sólo si agregas una tabla nueva. |
| `create_schedules.sh` | Crea las tareas programadas (por ejemplo, la sincronización diaria del tipo de cambio). | No: `start.sh` lo llama. |
| `create_queues.sh` | Crea las colas SQS entre servicios (hoy, las de SmartBilling hacia COMMERCIAL y hacia FINANCE), sus colas de fallidos, los permisos de quien envía y de quien consume, y el disparador hacia el Lambda que la vacía. No borra nada. | `start.sh` lo llama en el despliegue completo. Tú, sólo si agregas una cola (caso B, paso 4). |
| `create_private_network.sh` | Crea la red privada y la instancia RDS PostgreSQL que comparten los servicios transaccionales (WMS, BILLING, COMMERCIAL y FINANCE): VPC, instancia NAT t4g.nano (fck-nat) que se repone sola, salida directa a DynamoDB y RDS db.t4g.micro sin acceso público. Una base de datos por servicio, cada una con su usuario y contraseña. Pide la contraseña del usuario maestro y no la guarda; al final imprime los valores para el `deploy.config` y el `.env` de cada servicio y el SQL que crea su base y su usuario. Idempotente; no borra nada. | Una sola vez, antes del primer despliegue de un servicio con base de datos. `start.sh` no lo llama. |
| `setup_db_admin_access.sh` | Deja la instancia NAT lista para administrar la base desde Session Manager (rol de Systems Manager, regla hacia el puerto 5432, reinicio para que el agente tome el rol). Sin costo, idempotente. Las bases y usuarios de cada servicio se crean desde esa sesión con `psql`; cada contraseña la pone quien administra con `\password <servicio>` y va sólo al `.env` del servicio. | Una sola vez, después de `create_private_network.sh`. |
| `setup_api_domain.sh` | Configura `api.bearsoft.com.bo`: certificado, dominio y la puerta de entrada `bearsoft-gateway`, con una ruta por servicio. | Sólo la primera vez o si algo del dominio falla. |
| `update_service_urls.sh` | Cambia en los `.env` las direcciones con las que los servicios se llaman entre sí. | No: `start.sh --urls` lo llama. |

Cada microservicio tiene, en su propia carpeta (`services/<servicio>/`), dos archivos que estos scripts leen:

- **`deploy.config`**: cómo se despliega (nombre del Lambda, memoria, tiempo máximo, nombre del API, tabla principal, CORS…).
- **`.env`**: la configuración del servicio. **Viaja completa a las variables del Lambda** en cada despliegue.

---

## 2. Antes de empezar (una sola vez por computadora)

Haz estos pasos la primera vez que vayas a desplegar desde una computadora nueva.

### 2.1. Instalar las herramientas

1. **Docker Desktop.** Descárgalo de <https://www.docker.com/products/docker-desktop/>, instálalo y ábrelo. Debe quedar abierto (el ícono de la ballena en la barra) mientras despliegas.
2. **AWS CLI versión 2.** En una Mac con chip Apple instala la versión **nativa (arm64)**: desde macOS 27 los binarios para Intel dan el error `Bad CPU type`.
   ```bash
   aws --version        # debe responder aws-cli/2.x
   ```
3. **jq** (lo usa `build_and_deploy.sh`):
   ```bash
   brew install jq
   jq --version
   ```

### 2.2. Configurar las credenciales de AWS

Todos los scripts usan el perfil **`deploy_ml`**.

1. Pide a tu responsable las claves de acceso (Access Key ID y Secret Access Key) del usuario de despliegue. **Nunca** las guardes en el repositorio.
2. Configúralas:
   ```bash
   aws configure --profile deploy_ml
   # AWS Access Key ID:     <la que te dieron>
   # AWS Secret Access Key: <la que te dieron>
   # Default region name:   us-east-1
   # Default output format: json
   ```
3. Comprueba que funcionan:
   ```bash
   aws sts get-caller-identity --profile deploy_ml
   ```
   Debe responder la cuenta `732887652913`. Si da error, las claves están mal copiadas.

### 2.3. Ubicarte en la carpeta correcta

Todos los comandos de esta guía se ejecutan **desde esta carpeta**:

```bash
cd /ruta/al/repositorio/app/services/ci/api
```

---

## 3. Caso A — Desplegar todo desde cero

Úsalo cuando la cuenta de AWS está vacía, o cuando quieres asegurarte de que **todo** quede desplegado y alineado. Es seguro repetirlo: lo que ya existe se actualiza, no se duplica.

**Tiempo aproximado:** de 40 a 60 minutos (cada servicio se construye en Docker).

### Paso 1. Revisar los `.env`

Para cada servicio (`auth`, `events`, `files`, `ml_functions`, `ai`, `quotes`, `commercial`, `mining_analysis`, `finance`, `billing`):

1. Abre `services/<servicio>/.env`.
2. Comprueba que **ningún valor tenga comas (`,`) ni llaves (`{` `}`)**. El despliegue pasa el `.env` a AWS en un formato donde la coma separa variables y la llave abre una estructura: un valor así rompe el despliegue a mitad de camino. Si necesitas una plantilla de URL, usa `%s` en lugar de `{nombre}`.

### Paso 2. Ejecutar el despliegue completo

```bash
./start.sh
```

El script hace, en este orden (ver la [sección 8](#8-referencia-el-orden-de-despliegue-y-por-qué)):

1. Crea las tablas DynamoDB que falten.
2. Despliega los servicios base: AUTH, EVENTS, FILES, ML_FUNCTIONS y AI.
3. Despliega QUOTES.
4. Despliega COMMERCIAL, MINING_ANALYSIS y FINANCE.
5. Despliega BILLING.
6. Crea las tareas programadas.
7. Crea las colas SQS entre servicios.
8. Configura el dominio `api.bearsoft.com.bo` y su puerta de entrada `bearsoft-gateway`.

No cierres la terminal mientras corre. Al final debe decir **`Proceso de despliegue finalizado. ✅`**.

### Paso 3. Configurar el dominio (sólo la primera vez en una cuenta nueva)

El paso 8 puede detenerse con un **AVISO** la primera vez. Es normal: el dominio necesita dos registros en **Cloudflare**, que se agregan a mano.

**3a. Si el aviso dice "valida el certificado en Cloudflare":**

1. Ejecuta:
   ```bash
   ./setup_api_domain.sh
   ```
2. Copia las dos columnas que imprime después de "Agrega este CNAME en Cloudflare". La primera es el **nombre**, la segunda el **destino**.
3. En Cloudflare, entra al dominio `bearsoft.com.bo` → **DNS** → **Add record**:
   - **Type:** `CNAME`
   - **Name:** la primera columna, **sin** `.bearsoft.com.bo.` al final.
   - **Target:** la segunda columna, **sin** el punto final.
   - **Proxy status:** **apagado** (nube gris, "DNS only").
4. Guarda y espera unos 5 minutos.
5. Vuelve a ejecutar `./setup_api_domain.sh` hasta que diga **"Certificado emitido."**

**3b. Cuando el certificado está emitido:**

1. El script imprime **"Destino para el CNAME 'api' en Cloudflare"**, seguido de una dirección del tipo `d-xxxxxxxx.execute-api.us-east-1.amazonaws.com`.
2. En Cloudflare agrega otro registro:
   - **Type:** `CNAME`
   - **Name:** `api`
   - **Target:** esa dirección.
   - **Proxy status:** **apagado** (nube gris). El certificado lo pone AWS, no Cloudflare.
3. Espera unos minutos y ejecuta otra vez `./setup_api_domain.sh`.
4. Al final, la **prueba de humo** debe mostrar las tres rutas con `HTTP 401 (OK)`. El 401 es lo correcto: significa que la petición **llegó al servicio**, y el servicio la rechazó porque no lleva token.

### Paso 4. Pasar las direcciones internas al dominio (sólo la primera vez)

Cuando la prueba de humo del paso 3 da 401 en todo:

```bash
./start.sh --urls
```

Esto cambia en los `.env` las direcciones con las que los servicios se llaman entre sí (`API_URL`, la única desde el 21-oct-2026) a `https://api.bearsoft.com.bo`, y vuelve a publicar **sólo la configuración** de esos servicios, sin reconstruirlos.

> El portal web (`portal/demo/js/config.js`) se actualiza aparte. Los despliegues de frontend no van en esta guía.

### Paso 5. Comprobar

Sigue la [sección 6](#6-cómo-comprobar-que-un-despliegue-salió-bien).

---

## 4. Caso B — Desplegar uno o varios microservicios

Úsalo cuando cambiaste el **código** de uno o varios servicios (archivos `.py` o `requirements.txt`).

**Tiempo aproximado:** de 3 a 6 minutos por servicio.

### Paso 1. Comprobar el servicio antes de desplegar

Desde la raíz del repositorio (`app/`), para cada servicio que vas a desplegar:

```bash
python tools/verification/verify_service.py services/<servicio>
```

Debe terminar en **`ALL PASS`**. Si dice `FAILED`, **no despliegues**: corrige primero.

### Paso 2. Desplegar

Vuelve a `services/ci/api` y escribe los nombres de las carpetas de los servicios, separados por espacio:

```bash
# Un servicio
./start.sh --redeploy commercial

# Varios servicios
./start.sh --redeploy commercial quotes finance
```

- **No importa en qué orden los escribas**: el script los despliega siempre en el orden correcto (base primero, después los dueños de datos, después el resto).
- Al terminar, el script revisa el dominio y agrega al gateway las rutas de un servicio nuevo.

Los nombres válidos son los de las carpetas: `auth`, `events`, `files`, `ml_functions`, `ai`, `quotes`, `commercial`, `mining_analysis`, `finance`, `billing`.

### Si el microservicio es nuevo

`./start.sh --redeploy <servicio>` sólo despliega los servicios que están en su lista `ORDER`: con un nombre que no está ahí **no hace nada y termina sin error**. Antes del primer despliegue, en `services/ci/api`:

1. **`start.sh`**: agrega el servicio a `ORDER`, en el lugar que le toca (después de los servicios a los que llama), con `--skip-table-creation` si sus tablas las crea `create_dynamodb_tables.sh`. Si su `.env` llama a otros servicios, agrégalo también a `URL_CONSUMERS`.
2. **`update_service_urls.sh`**: el mismo servicio en `SERVICES`, si lo agregaste a `URL_CONSUMERS`.
3. **`setup_api_domain.sh`**: su prefijo en `ROUTES` (`"v1/<prefijo>:<FUNCTION_NAME>"`), o `api.bearsoft.com.bo` no lo encuentra.
4. **`create_dynamodb_tables.sh`**: sus tablas en `TABLES` (ver el paso 3), creadas antes del despliegue.
5. **Su `deploy.config`**: `CORS_ALLOW_METHODS` si expone PATCH o DELETE.

Después, el despliegue es el mismo que el de cualquier servicio:

```bash
./start.sh --redeploy finance
```

El Lambda, su rol y su API los crea `build_and_deploy.sh` la primera vez; al terminar, `start.sh` agrega la ruta al gateway.

### Paso 3. Si agregaste una tabla DynamoDB nueva

1. Agrégala a la lista `TABLES` de `create_dynamodb_tables.sh`, con el formato `"nombre:clave:S"` o `"nombre:clave_particion:S:clave_orden:S"`.
2. Agrega su nombre al `.env` del servicio que la usa.
3. Ejecuta **antes** de desplegar el servicio:
   ```bash
   ./create_dynamodb_tables.sh
   ```

### Paso 4. Si agregaste una cola SQS nueva

`./start.sh --redeploy` no crea colas. Para una cola nueva:

1. Agrégala a la lista `QUEUES` de `create_queues.sh`, con el formato `"cola.fifo|lambda_que_consume|lambda_que_envía|visibilidad_s|retención_s|recepciones|descripción"`.
2. Agrega su URL al `.env` del servicio que envía (sin comas ni llaves).
3. Despliega **primero** los dos servicios, el que envía y el que consume: el consumidor tiene que saber atender los mensajes antes de recibirlos.
4. Después ejecuta:
   ```bash
   ./create_queues.sh
   ```

Se puede repetir cuando quieras: deja cada cola, sus permisos y su disparador como dice la lista.

Para ver si algo quedó sin atender en una cola de fallidos:

```bash
aws sqs get-queue-attributes --profile deploy_ml --region us-east-1 \
  --queue-url https://sqs.us-east-1.amazonaws.com/732887652913/commercial-live-requests-dlq.fifo \
  --attribute-names ApproximateNumberOfMessages
```

### Paso 5. Comprobar

Sigue la [sección 6](#6-cómo-comprobar-que-un-despliegue-salió-bien).

### Desplegar todos los servicios sin tocar tablas ni tareas programadas

```bash
./start.sh --redeploy
```

---

## 5. Caso C — Cambios que NO necesitan reconstruir Docker

Si **no cambiaste código** (ningún `.py` ni `requirements.txt`), no hace falta reconstruir el paquete en Docker, que es la parte lenta. Hay tres situaciones.

### C1. Cambiaste un valor del `.env` (configuración del servicio)

Ejemplos: un umbral de negocio, el nombre de una tabla, un tiempo de espera.

1. Edita `services/<servicio>/.env`. Recuerda: **sin comas ni llaves** en los valores.
2. Publica sólo la configuración:
   ```bash
   ./build_and_deploy.sh --path ../../<servicio> --skip-code-update --skip-table-creation
   ```
   Ejemplo:
   ```bash
   ./build_and_deploy.sh --path ../../commercial --skip-code-update --skip-table-creation
   ```
3. Tarda menos de un minuto. El Lambda usa el código que ya tenía, con la configuración nueva.

### C2. Cambiaste el CORS de un servicio (por ejemplo, para permitir PATCH)

El CORS de **cada** API se declara en el `deploy.config` de **su** servicio:

```bash
CORS_ALLOW_METHODS="GET,POST,PUT,PATCH,DELETE,OPTIONS"
```

- Hoy lo declaran AUTH, COMMERCIAL y BILLING, que son los que tienen rutas `PATCH`.
- Un servicio **sin** esa variable conserva el CORS que ya tiene: el despliegue no lo toca.

Para aplicar un cambio:

1. Edita la línea `CORS_ALLOW_METHODS` del `deploy.config` del servicio.
2. Publica sin reconstruir:
   ```bash
   ./build_and_deploy.sh --path ../../<servicio> --skip-code-update --skip-table-creation
   ```
3. Comprueba el resultado:
   ```bash
   aws apigatewayv2 get-apis --profile deploy_ml --region us-east-1 \
     --query "Items[].[Name,join(',',CorsConfiguration.AllowMethods)]" --output table
   ```

### C3. Cambiaste las direcciones entre servicios o el dominio

```bash
./start.sh --urls
```

Sólo funciona si el dominio responde (la prueba de humo da 401). Si no responde, no cambia nada y lo dice.

---

## 6. Cómo comprobar que un despliegue salió bien

Haz las tres comprobaciones. **Un despliegue no está terminado hasta comprobarlo.**

**1. El Lambda se actualizó ahora.** La fecha debe ser de hace pocos minutos (está en hora UTC, Bolivia es UTC−4):

```bash
aws lambda get-function-configuration --profile deploy_ml --region us-east-1 \
  --function-name <nombre-del-lambda> --query "[LastModified,LastUpdateStatus,CodeSize]"
```

Los nombres de los Lambda están en `FUNCTION_NAME` de cada `deploy.config` (por ejemplo, `commercial-handler-service`). El estado debe ser `Successful`.

**2. No hay errores al arrancar.** Revisa los registros de los últimos 15 minutos:

```bash
aws logs tail /aws/lambda/<nombre-del-lambda> --profile deploy_ml --region us-east-1 \
  --since 15m --filter-pattern "?ERROR ?Traceback"
```

Si no imprime nada, está bien. Un error típico al arrancar es una variable faltante en el `.env`: el servicio **se niega a arrancar** a propósito, y el registro dice cuál falta.

**3. El servicio responde por el dominio.** Cada servicio tiene su healthcheck y su documentación bajo su propio prefijo:

```bash
curl https://api.bearsoft.com.bo/v1/commercial/health  # {"Api Healthcheck": "OK", ...}
open https://api.bearsoft.com.bo/v1/commercial/docs     # Swagger
```

Y un endpoint protegido, sin token, debe responder `401`:

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://api.bearsoft.com.bo/v1/commercial/datasets
```

---

## 7. Problemas conocidos y cómo resolverlos

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `Bad CPU type in executable` al usar `aws` | AWS CLI para Intel en una Mac con chip Apple | Reinstala AWS CLI v2 nativo (arm64). |
| `Cannot connect to the Docker daemon` | Docker Desktop cerrado | Ábrelo y espera a que la ballena quede quieta. |
| El despliegue termina bien pero el Lambda sigue con el código viejo | Con red lenta, la subida a S3 puede devolver "éxito" sin haber subido | Compara `LastModified` y `CodeSize` (sección 6.1). Si no cambiaron, repite el despliegue con una red estable. |
| El despliegue se corta al pasar las variables de entorno | Un valor del `.env` tiene coma o llave | Quita la coma o la llave (sección 3, paso 1) y repite. |
| El servicio no arranca: `Required environment variable "X" is not configured.` | Falta una variable en el `.env` | Agrégala y publica la configuración (caso C1). |
| El navegador da `Failed to fetch` en un botón que guarda | El API no permite ese método en CORS (por ejemplo, PATCH) | Caso C2. |
| La prueba de humo del dominio da `000` | El registro `api` de Cloudflare todavía no existe o no se propagó | Revisa el registro (sección 3, paso 3b) y espera unos minutos. |
| La prueba de humo da `404` | La ruta no existe en el servicio, o el dominio apunta a otro lado | Vuelve a ejecutar `./setup_api_domain.sh`: deja el dominio entero apuntando a `bearsoft-gateway`. |
| Una ruta nueva responde `404` desde el dominio pero no desde su URL `execute-api` | El prefijo no está en el gateway | Agrega el prefijo a la lista `ROUTES` de `setup_api_domain.sh` y vuelve a ejecutarlo. |
| El armado falla en `pip install` con `No matching distribution` | Una librería no tiene versión lista para Linux y Python 3.14 (`Dockerfile.lambda` no compila, a propósito) | Busca otra librería o, si no hay alternativa, dale a ese servicio su propio `Dockerfile`. |
| El armado se corta descargando (`Timeout`, `Operation too slow`) | La red o el servidor de descargas | Vuelve a intentar; ya no se instalan paquetes del sistema, que eran la descarga más pesada (21-oct-2026). |
| Error de `pydantic_core` al arrancar el Lambda | Paquete compilado para otra arquitectura | `build_and_deploy.sh` ya construye para `linux/amd64`. Si aparece, revisa que nadie haya cambiado esa línea. |

Si algo falla y no está en la tabla: **lee primero los registros de CloudWatch** (sección 6.2). Casi siempre dicen exactamente qué pasó.

---

## 8. Referencia: el orden de despliegue y por qué

| # | Qué | Por qué en este lugar |
|---|---|---|
| 1 | Tablas DynamoDB | Un Lambda que arranca contra una tabla inexistente falla en la primera petición, no en el despliegue: el error aparecería tarde y lejos de su causa. |
| 2 | AUTH, EVENTS, FILES, ML_FUNCTIONS, AI | Son la base. Todos los demás validan el token contra AUTH, registran auditoría en EVENTS, guardan archivos en FILES y piden sus cálculos a ML_FUNCTIONS; sus valores de negocio los lee cada uno de sus propias tablas. |
| 3 | QUOTES | Dueño del tipo de cambio y de los factores que COMMERCIAL y FINANCE piden. |
| 4 | COMMERCIAL, MINING_ANALYSIS, FINANCE | Consumen lo anterior. COMMERCIAL une INGEST, ANALYTICS y OPTIMIZATION desde el 23-oct-2026. |
| 5 | BILLING | SmartBilling, independiente de SmartDecisions. |
| 6 | Tareas programadas | Necesitan que los Lambdas existan. |
| 7 | Colas SQS | Leen los roles de los Lambdas que envían y consumen, y el consumidor tiene que saber atender los mensajes antes de que el disparador se los entregue. |
| 8 | Dominio y gateway | Necesita que los Lambdas existan. Se repite en cada despliegue porque es seguro repetirlo y agrega las rutas de un servicio nuevo. |

### Las direcciones públicas

| Servicio | Dirección |
|---|---|
| AUTH | `https://api.bearsoft.com.bo/v1/auth/...` y `/v1/users/...` |
| EVENTS | `https://api.bearsoft.com.bo/v1/events/...` |
| FILES | `https://api.bearsoft.com.bo/v1/s3/...` |
| ML_FUNCTIONS | `https://api.bearsoft.com.bo/v1/classification/...`, `/v1/common/...`, `/v1/prediction/...` |
| QUOTES | `https://api.bearsoft.com.bo/v1/quotes/...` |
| COMMERCIAL | `https://api.bearsoft.com.bo/v1/commercial/...` |
| FINANCE | `https://api.bearsoft.com.bo/v1/finance/...` |
| MINING_ANALYSIS | `https://api.bearsoft.com.bo/v1/mining-analysis/...` |
| AI | `https://api.bearsoft.com.bo/v1/ai/...` |
| BILLING | `https://api.bearsoft.com.bo/v1/billing/...` |

**Costo del dominio:** el certificado de ACM, el dominio de API Gateway, el API `bearsoft-gateway` y sus rutas, y el DNS de Cloudflare no tienen costo. Se paga sólo por llamada, igual que con las direcciones `execute-api` de antes.

### Cómo está armado el dominio

Una sola puerta de entrada, el API HTTP **`bearsoft-gateway`**, recibe todo lo que llega a `api.bearsoft.com.bo` y lo envía al Lambda de cada servicio según el prefijo: `ANY /v1/commercial/{proxy+}` → Lambda de COMMERCIAL, y así con cada uno. El Lambda recibe la ruta **completa** (`/v1/commercial/datasets`) en el formato de evento 2.0, así que los servicios no saben ni necesitan saber que hay un dominio delante. El CORS del dominio se define una sola vez, en el gateway.

Los servicios propios no tienen API por servicio: su `deploy.config` no lleva `API_NAME`, así que `build_and_deploy.sh` no lo crea y sólo se llega a ellos por el gateway. La excepción es EVENTS, que conserva `events-handler-service` porque el entorno de desarrollo de BINARIA apunta a esa URL.

**Si un servicio agrega un prefijo de rutas nuevo** (un `APIRouter(prefix = '/v1/algo')` que no estaba), agrégalo a la lista `ROUTES` de `setup_api_domain.sh` y ejecuta el script.

---

## 9. La base PostgreSQL compartida: cómo se armó y cómo se administra

Los servicios transaccionales (WMS, BILLING, COMMERCIAL y FINANCE) usan una sola instancia RDS PostgreSQL, **cada uno con su propia base de datos, su usuario y su contraseña**. PostgreSQL no consulta entre bases distintas, así que ningún servicio puede leer las tablas de otro. El resto sigue en DynamoDB. Se armó el 10-nov-2026 con estos pasos; sirven igual para rehacerla en otra cuenta.

### Lo que quedó creado

| Recurso | Valor |
|---|---|
| Instancia RDS | `bearsoft-postgres` — PostgreSQL 18, `db.t4g.micro`, 20 GB, una zona, sin acceso público, cifrada, protección contra borrado, 7 días de respaldo, SSL obligatorio (`rds.force_ssl = 1`) |
| Dirección | `bearsoft-postgres.cwi4asu25chp.us-east-1.rds.amazonaws.com`, puerto 5432 |
| Usuario maestro | `bearsoft_admin`. Sólo crea bases y usuarios; ningún servicio lo usa. Su contraseña la puso Rafael y no está en ningún archivo ni en Secrets Manager |
| Red | VPC `vpc-0026d4620efe85a8d` (10.40.0.0/16): una subred pública para la NAT y dos privadas en dos zonas |
| Salida a internet | Instancia NAT `i-0ccca9cb40756e2f8` (t4g.nano, imagen fck-nat), con alarmas que la recuperan o la reinician solas. No se usa NAT Gateway: cuesta ~US$ 33 al mes contra ~US$ 7,40 |
| Salida a DynamoDB | Endpoint de tipo gateway, gratuito: las tablas DynamoDB no pasan por la NAT |
| Bases y usuarios | `wms`, `billing`, `commercial` y `finance`, cada base cuyo dueño es el usuario del mismo nombre, sin acceso para nadie más |
| Costo | ~US$ 22 al mes (RDS ~US$ 14,6 más NAT ~US$ 7,40) |

### Paso 1. Crear la red, la NAT y la instancia

```bash
cd services/ci/api
./create_private_network.sh
```

Pide la contraseña del usuario maestro (no se ve al escribirla y no se guarda). La base tarda entre 5 y 10 minutos. Al terminar imprime los valores para el `deploy.config` y el `.env` de cada servicio. Es idempotente: si algo ya existe, lo deja como está.

> El 10-nov la instancia se creó primero con la contraseña administrada por Secrets Manager y después se pasó a contraseña propia desde la consola (RDS → `bearsoft-postgres` → Modificar → «Autoadministrado» → Aplicar inmediatamente), lo que borró el secreto. Ya no hace falta: el script pide la contraseña.

### Paso 2. Dejar la NAT lista para administrar la base

```bash
./setup_db_admin_access.sh
```

Le da a la instancia NAT un rol de Systems Manager (`AmazonSSMManagedInstanceCore`) y le permite llegar al puerto 5432 de la base. Necesita un perfil de AWS con permisos de IAM. **Reinicia la NAT** al asociarle el rol: una instancia que arrancó sin rol deja su agente de Systems Manager sin credenciales y la sesión responde «*is not connected*» (pasó el 10-nov). Sin costo.

### Paso 3. Entrar a la base

1. Consola de AWS → EC2 → instancia `bearsoft-private-nat` → **Conectar** → **Session Manager** → Conectar. Se abre una terminal en el navegador, sin claves SSH ni puertos abiertos.
2. La primera vez, instalar el cliente:
   ```bash
   sudo dnf install -y postgresql17
   ```
3. Conectarse como el usuario maestro (pide su contraseña):
   ```bash
   psql "host=bearsoft-postgres.cwi4asu25chp.us-east-1.rds.amazonaws.com user=bearsoft_admin dbname=postgres sslmode=require"
   ```
   El aviso «psql major version 17, server major version 18» es normal: el cliente 17 funciona con el servidor 18.

### Paso 4. Crear la base y el usuario de un servicio

Dentro de `psql`, sin contraseñas a la vista (ejemplo con `billing`):

```sql
CREATE ROLE billing LOGIN;
GRANT billing TO bearsoft_admin;          -- deja al maestro crear la base a nombre de billing
CREATE DATABASE billing OWNER billing;
REVOKE ALL ON DATABASE billing FROM PUBLIC;
```

Y la contraseña del usuario, que `psql` pide dos veces sin mostrarla y envía cifrada (no queda en pantalla ni en el historial):

```
\password billing
```

Para comprobar:

```sql
SELECT datname, pg_get_userbyid(datdba) AS owner, datacl
FROM pg_database WHERE datname IN ('wms', 'billing', 'commercial', 'finance');
```

Cada base debe tener como dueño a su usuario y en `datacl` sólo a ese usuario. `\q` para salir.

### Paso 5. Conectar un servicio

En su `deploy.config` (`build_and_deploy.sh` pone el Lambda en la red privada cuando están los tres):

```
VPC_ID=vpc-0026d4620efe85a8d
PRIVATE_SUBNET_IDS=subnet-055c08b73630d98ef,subnet-02438e837f9aad3cc
INTERNAL_SG_ID=sg-0ac7095f7df0a1469
```

En su `.env` (nombres de `core/db_connection.py`, los mismos de LOCALIZATION):

```
DB_USER='billing'
DB_HOST='bearsoft-postgres.cwi4asu25chp.us-east-1.rds.amazonaws.com'
DB_PORT=5432
DATABASE='billing'
DB_DIALECT='postgresql+psycopg2'
DB_POOL_SIZE=1
DB_MAX_OVERFLOW=0
DB_SSLMODE='require'
DB_PASSWORD=...   # la pone quien la creó en el paso 4
```

Una conexión por proceso porque cada ejecución de Lambda en paralelo tiene su propio pool y la `db.t4g.micro` acepta unas 80 conexiones. Cuando haga falta más, va un RDS Proxy delante y se sube `DB_POOL_SIZE`.

### Paso 6. Las tablas y los parámetros del servicio

Las tablas no se escriben en SQL: las crea SQLAlchemy desde los modelos del
servicio (`Base.metadata.create_all`), como LOCALIZATION y TRADE, y las que ya
existen no se tocan. Lo hace el propio servicio cada vez que arranca; antes
del primer despliegue se puede hacer lo mismo desde la computadora, por el
túnel. Lo único que se aplica a mano son los parámetros: el archivo de INSERT
del servicio, ejecutado **directamente sobre la base por un túnel de Session
Manager** (Rafael, 11-nov-2026), sin costo, sin abrir el RDS a internet y sin
claves SSH.

**Requisitos en la computadora (una sola vez):** el plugin de Session Manager
(`brew install --cask session-manager-plugin`) y el cliente `psql`
(`brew install libpq`). Homebrew no enlaza `libpq` al `PATH`; se agrega así:

```bash
echo 'export PATH="/opt/homebrew/opt/libpq/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
```

Las sesiones las abre el usuario IAM del perfil `deploy_ml` (`terraform`):
por eso se llaman `terraform-…`. Un túnel sin tráfico se cierra solo a los
20 minutos (*«timed out due to inactivity»*). Con el túnel abierto,
`nc -vz 127.0.0.1 15432` comprueba que el puerto local llega a la base.

**La primera vez de un servicio, en este orden** (ejemplo con BILLING):

1. **Comprobar que la base y el usuario existen.** En la sesión de la NAT
   (paso 3), conectado como `bearsoft_admin`: `\l` tiene que listar la base
   `billing` y `\du` el usuario `billing`. Si falta alguno, el paso 4.

2. **Abrir el túnel**, en una terminal de la computadora que queda abierta
   mientras dure:

   ```bash
   aws ssm start-session --profile deploy_ml --region us-east-1 \
       --target i-0ccca9cb40756e2f8 \
       --document-name AWS-StartPortForwardingSessionToRemoteHost \
       --parameters '{"host":["bearsoft-postgres.cwi4asu25chp.us-east-1.rds.amazonaws.com"],"portNumber":["5432"],"localPortNumber":["15432"]}'
   ```

   `i-0ccca9cb40756e2f8` es la instancia NAT (`bearsoft-private-nat`). Debe
   responder «*Waiting for connections...*». El puerto 15432 de la
   computadora queda unido al 5432 de la base.

3. **Crear las tablas.** Al desplegar, el servicio las crea solo en su primer
   arranque. Para tenerlas antes (y cargar los parámetros sin esperar el
   despliegue), en otra terminal, desde la raíz del repo, con el `.env` del
   servicio en su carpeta (no pide nada: toma la contraseña del `.env`):

   ```bash
   cd services/billing
   DB_HOST=127.0.0.1 DB_PORT=15432 ../../../.venv/bin/python -c "
   from core.db_connection import ENGINE, Base
   from models.billing import MODEL_TABLES
   from models.billing_tables import TABLES, LegacyBase
   Base.metadata.create_all(ENGINE, tables = MODEL_TABLES)
   LegacyBase.metadata.create_all(ENGINE, tables = TABLES)
   print('Tablas creadas.')"
   cd ../..
   ```

   Es el mismo `create_all` del `lifespan` de `main.py`: sólo crea lo que
   falta. Las tablas `billing_legacy_*` son las que usan los servicios que
   todavía no pasaron al modelo relacional; se van al terminar la migración.

4. **Cargar los parámetros**, con el usuario del servicio (`psql` pide su
   contraseña, la del `.env` del servicio):

   ```bash
   psql "host=127.0.0.1 port=15432 user=billing dbname=billing sslmode=require" \
       -f services/billing/models/billing_parameters.sql
   ```

   Cada línea responde `INSERT 0 1`. Se puede volver a aplicar: reescribe
   los valores del documento. El archivo se genera de `docs/parametros.md`
   con `python -m tools.seeds.seed_service_parameters billing --sql` (una
   prueba lo mantiene igual al documento); cada servicio sobre PostgreSQL
   tiene el suyo.

5. **Comprobar** con el paso 7. Al terminar, `Ctrl+C` en la terminal del
   túnel lo cierra.

El Lambda del servicio llega a la base porque su `deploy.config` declara
`VPC_ID`, `PRIVATE_SUBNET_IDS` e `INTERNAL_SG_ID` (los imprime
`create_private_network.sh`); con esas tres variables `build_and_deploy.sh`
lo despliega en la red privada.

### Paso 7. Entrar a la base de un servicio y ver sus tablas

Con el usuario del servicio, que es el dueño de su base (ejemplo con
`billing`). Desde la computadora, con el túnel abierto (paso 6.2):

```bash
psql "host=127.0.0.1 port=15432 user=billing dbname=billing sslmode=require"
```

o desde la sesión de la NAT (paso 3), sin túnel:

```bash
psql "host=bearsoft-postgres.cwi4asu25chp.us-east-1.rds.amazonaws.com user=billing dbname=billing sslmode=require"
```

Si ya estás dentro de `psql` como `bearsoft_admin`, `\c billing billing`
cambia a la base `billing` con su usuario (pide su contraseña).

Dentro de `psql`:

| Comando | Qué muestra |
|---|---|
| `\dt` | Las tablas de la base (BILLING: 45 `billing_*` más las `billing_legacy_*` de la migración) |
| `\d billing_products` | Las columnas, índices, claves y restricciones de una tabla |
| `\dT+` | Los tipos `ENUM` (`billing_sale_status`, `billing_movement_type`…) con sus valores |
| `SELECT count(*) FROM billing_parameters;` | Cuántos parámetros hay (BILLING: 72) |
| `SELECT code, value FROM billing_parameters ORDER BY code;` | Los parámetros con su valor |
| `\x` | Alterna la vista en columnas o en fichas, útil para filas anchas |
| `\q` | Sale |

### Cuando crezca

Por orden, según se necesite: agrandar la instancia y activar el crecimiento automático del disco; RDS Proxy (las conexiones se agotan antes que la capacidad); réplica de lectura para reportes; llevar la base del WMS a su propia instancia (un volcado y una restauración, sin tocar a los demás); Aurora, que sigue siendo PostgreSQL. Para pasar de la instancia NAT al NAT Gateway: crear el gateway en la subred pública y cambiar la ruta `0.0.0.0/0` de la tabla privada (`replace-route`); ni el código ni los Lambdas cambian.

