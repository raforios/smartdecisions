---
paths:
  - "services/*/schemas/*.py"
  - "services/*/models/*.py"
  - "services/*/services/*.py"
  - "services/*/routes/*.py"
---

# Datos — propiedad, normalización y canales de entrada

Se cargan solos al tocar una capa que escribe o lee datos del cliente.
Amplían `CLAUDE.md` §8; no lo contradicen.

## Propiedad

Cada conjunto que entra —por archivo o por API, de ventas, cobros, stock,
visitas o rutas— queda grabado con **el usuario autenticado que lo cargó**.

- No se acepta una carga sin dueño.
- El dueño **no se deriva del contenido** del archivo.
- Ningún proceso posterior lee un dato sin volver a pasar por él.

## Normalización

Lo que describe **al cliente** —nombre, coordenadas, dirección, zona, ciudad,
canal, tipo de local, contacto— vive **una sola vez** en el maestro de
clientes. El archivo de transacciones sólo lo identifica.

1. Un cliente que no existe **se da de alta**; uno que ya existe **no se
   reescribe**: sólo se completan los campos que el maestro tenía vacíos. Una
   recarga no puede deshacer una corrección.
2. Lo que el archivo no traiga **se toma del maestro**. Cargar ventas sin
   coordenadas no puede apagar Rutas si esas coordenadas ya se conocían.
3. El maestro se alimenta desde **tres puertas**: la carga de archivo, el API y
   el terreno —un vendedor que visita una dirección nueva da de alta al cliente
   ahí mismo.
4. Sobrescribir es un acto **explícito y aparte** (`PATCH` del cliente), nunca
   el efecto secundario de volver a leer un archivo.

Coordenada exactamente 0 = sin dato, no el Golfo de Guinea.

## Canales de entrada

Todo proceso de carga expone **los dos**:

| Canal | Cómo |
|---|---|
| **API** | DTOs Pydantic con identificadores en inglés, mismo validador y mismos códigos de error que el archivo. Aceptación parcial: la fila inválida se aparta con su motivo y el resto entra. |
| **Archivo** | Sube por **FILES** a S3; el servicio lo lee por su clave. El binario no atraviesa API Gateway (límite de 10 MB). |

Las cabeceras del archivo van en **castellano**; los campos del API, en inglés.
El mapeador entre ambos se deriva del contrato, nunca se escribe a mano.

## SmartBilling como fuente de SmartDecisions

Un comercio que factura con SmartBilling no llena archivos: con
`send_to_smartdecisions` encendido, lo que registra alimenta su
SmartDecisions a medida que ocurre.

- **A COMMERCIAL:** cada venta (`/v1/commercial/sales/live`), cada producto
  guardado (`/v1/commercial/products`), el stock del día
  (`/v1/commercial/stock/live`), cada compra recibida
  (`/v1/commercial/purchases/live`) y cada anulación o su reversión
  (`/v1/commercial/reversals`, registrada aparte para que las ventas queden
  netas).
- **A FINANCE:** las cifras del mes en que hubo un cambio y de los meses
  siguientes.
- **Cómo viaja:** nunca por HTTP directo desde la operación. Se deja en la
  cola FIFO `commercial-live-requests.fifo`, agrupada por comercio, con la
  ruta, el cuerpo y **el token del cajero**, sólo después de confirmada la
  operación. Así SmartDecisions la guarda bajo la misma empresa, pasa por la
  misma ruta, validación y auditoría que una llamada al API, y nunca se
  entera de algo que no se guardó.
- Se arma con lo que BILLING guardó, no con lo que llegó en el pedido.
