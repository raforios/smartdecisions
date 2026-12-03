# SmartBilling

> Qué es SmartBilling, qué hace y las reglas de negocio vigentes. Las reglas
> técnicas viven en `CLAUDE.md`; el detalle técnico, en
> `services/billing/README.md` y `docs/siat/SIAT.md`; el estado y lo
> pendiente, en `docs/billing/estado.md`.

## Producto

Facturación y punto de venta para comercios en Bolivia, como SaaS de
BearSoft, con las farmacias como primer vertical. Se vende solo o junto a
SmartDecisions; un comercio que tiene los dos puede alimentar su
SmartDecisions desde SmartBilling (`.claude/rules/datos.md`).

- **Backend:** BILLING (FastAPI sobre Lambda, PostgreSQL).
- **Portal:** `portal/billing/` en `smartbilling.bearsoft.com.bo` (bucket
  `bearsoft-smartbilling-portal`, CloudFront `EWVWU4A03ZZ4Z`).
- **SIN:** facturación electrónica en línea, modalidad computarizada, contra
  el ambiente piloto. Sistema autorizado «sistema.SmartBilling», estado EN
  PRUEBAS, NIT 4746720010.

## Qué hace

- **Operación:** mostrador, caja y egresos, recepción por lotes (PEPS y
  vencimientos), catálogo con los códigos del SIN de cada producto, ventas,
  tablero, kárdex y ajustes.
- **Venta:** al contado o a crédito en cuotas con sus cobros; pagos
  combinados con su código del SIN; QR separado en transferencia bancaria (7)
  y billetera móvil (32). Maestro de clientes por NIT o CI.
- **Compras:** proveedores registrados con tipos, órdenes de compra con fecha
  de entrega y plan de pagos, recepción por partes, compra al contado o a
  crédito, boletas de pago y cuentas por pagar.
- **Facturación:**
  - La venta se guarda primero; la factura sale numerada y PENDING y el envío
    al SIN corre desde la cola `billing-invoice-requests.fifo`. El portal
    espera la respuesta antes de imprimir.
  - Rechazada, queda REJECTED con el motivo del SIN y se emite de nuevo
    (pide un CUFD nuevo si el rechazo fue por el CUFD o el CUF). Una PENDING
    tiene «Enviar al SIN».
  - Sin conexión con el SIN, sale fuera de línea con el mismo número y la
    contingencia automática la manda en paquete (regla
    `billing-siat-contingency`, cada 5 minutos).
  - La conexión al SIN se reintenta (`SIAT_CONNECT_TIMEOUT_SECONDS`,
    `SIAT_CONNECT_RETRIES`); lo que conectó nunca se reenvía. La respuesta
    no tiene límite: una recepción del piloto tarda ~30 s.
  - Anulación hasta el día 9 del mes siguiente, y su reversión una sola vez
    en el mismo plazo, con aviso al comprador.
  - Facturas manuales de contingencia (CAFC): registro, transcripción y
    envío; historial de CUFD de 7 días. Sin probar en el piloto.
  - Interruptor de facturación en Configuración, apagado por defecto.
- **Correo:** factura en PDF + XML desde `facturas@bearsoft.com.bo`, reenvío
  desde Ventas y aviso de anulación al comprador.
- **SmartDecisions:** con «Enviar a SmartDecisions» activado (apagado por
  defecto), ventas, productos, stock, compras, cobros y anulaciones van a
  COMMERCIAL y las cifras mensuales a FINANCE, por cola.
- El frontend usa `portal/common/`, igual que SmartDecisions.

## Decisiones vigentes

### Cambios, sin devoluciones

1. **No hay devoluciones; sólo cambios.** Del dinero cobrado nunca sale nada
   de la caja.
2. Los cambios se habilitan por comercio, con un plazo de **24 o 48 horas**
   que elige cada comercio; pasado el plazo no hay cambio. Otro plazo sólo
   con un desarrollo que el comercio pague.
3. Un cambio es por el valor exacto, o el cliente paga la diferencia para
   llevarse otro producto o varios por el mismo valor o más; nunca menos. La
   diferencia se paga al contado, por cualquier medio, nunca en cuotas.
4. **Una venta a crédito no tiene cambios:** el cliente confirma su pedido
   antes de retirarlo y mientras no lo retire cambia lo que quiera.
5. **Ante el SIN, un cambio:**
   - **Por el mismo precio:** la factura no se toca. Para el SIN el producto
     es indiferente (ambos son similares en su catálogo): el cambio es sólo
     un movimiento local de inventario.
   - **Por un precio mayor:** se anula la factura, se emite una nueva por el
     nuevo monto y se cobra la diferencia. El cambio va al día de la factura
     anulada y la diferencia se anota en la caja actual como sobrante de una
     venta modificada.
   - Sin factura, el cambio es un movimiento simple de stock y caja.
6. **Un producto fallado** no es un cambio: el comercio está obligado a
   cambiarlo, no va al SIN, y se registra como ajuste de inventario con
   motivo «falla» (sale la unidad fallada y sale la nueva), sin documento ni
   movimiento de caja.
7. Las reglas las fija BearSoft como dueño del SaaS. Un cliente con reglas
   distintas se evalúa por tiempo y costo de desarrollo.

### Compras y egresos

1. **Compras y egresos no son lo mismo.**
   - **Las compras son recurrentes y programadas.** El administrador ve en
     su tablero lo que hay que comprar y arma una orden de compra por
     proveedor registrado. La orden es una lista de compras: se crea sola
     con el producto que baja de su mínimo (un borrador automático por
     sucursal) o a mano aunque nada esté en el mínimo; se puede incluir o
     excluir cualquier producto. Tras los acuerdos con el proveedor se
     completa con la fecha de entrega, los montos y si es al contado o a
     crédito (cuotas y vencimientos), y de ahí salen las boletas de pago.
   - **La orden se cierra con la entrega.** Se recibe sólo del proveedor
     elegido, sin productos que no pidió ni más de lo pendiente. Al contado
     pasa de ABIERTA a PAGADA en el mismo flujo; a crédito, las boletas
     entran en vigencia con la recepción.
   - **Boletas de pago:** al abrir la caja se verifican los vencimientos;
     una boleta vencida **por pagar** impide abrirla. MANAGER o ADMIN pueden
     pasarla a un **estado intermedio** (pago externo) para abrir; si no se
     cierra ese día con el número de factura o recibo, el cierre de caja la
     devuelve a **por pagar** y lo avisa.
   - **Los egresos de caja** son los pagos para operar el local (servicios,
     insumos, transporte, técnicos), con un formulario. Cada **tipo** de
     egreso es configurable y exige factura o recibo según el tipo.
2. Todo egreso lleva su tipo; el pago a un proveedor también.
3. La forma de pago es efectivo por defecto. Nada se recibe ni se paga sin
   una caja abierta vigente; pagado por otro medio, igual se emite la boleta
   de egreso.
4. **El egreso se registra al sacar el dinero**, con su boleta. El
   comprobante de quien recibió el pago es un dato (número de factura o
   comprobante), no un archivo, y se agrega cuando lo hay. Sin comprobante
   el egreso se puede anular (el gasto no se hizo); con su comprobante, no.
   La compra y el egreso que la paga nunca se anulan.
5. **Una caja se cierra sólo cuando todo cuadró:** ningún egreso suyo sin
   comprobante.
6. Proveedores registrados antes, con NIT obligatorio: el fabricante de un
   producto y el proveedor de un pedido nunca se crean desde el producto o
   el pedido.

### Modelo y flujo mínimos

- **Lo mínimo del modelo:** el comercio con sus datos parametrizables;
  facturas con sus datos parametrizables; catálogo; inventario; movimientos
  de inventario; sucursales con inventario propio; proveedores con tipos
  (una tabla); clientes; ventas que emiten facturas; compras; cajas;
  egresos. Modelo de datos: `docs/billing/modelo_datos_tecnico.md`.
- **Flujo mínimo del comercio:** crear y configurar el negocio → catálogo,
  proveedores e inventario inicial → abrir caja → ventas, cada una con su
  salida en el kárdex y el cliente por NIT o CI, con o sin factura → al
  contado (caja) o a crédito (plan de pagos y cuenta por cobrar) → al stock
  mínimo, orden de compra → la recepción actualiza el inventario y el kárdex
  → compra al contado (egreso) o a crédito (cuenta por pagar) → cierre y
  conciliación diaria.

### Otras

- El QR se genera en el backend (`segno`).
- El correo sale de BearSoft, no del comercio (Amazon SES). Los rebotes se
  cubren con la lista de supresión de SES.
- Los textos del PDF y del correo viven en `billing_parameters`: la única
  excepción a «sin texto en el backend» (`CLAUDE.md` §6).
- Pagos con QR: transferencia bancaria si es de banco a banco; billetera
  móvil si es de una aplicación a la cuenta o al revés.
- Factura transcrita: descuenta stock y no entra en la caja; la diferencia
  se anota en la nota del cierre.
- Conseguir el CAFC le toca a cada contribuyente; en las pruebas, el
  contribuyente es BearSoft.
- `SIAT_TIMEOUT_SECONDS` queda en 30: bajarlo mandaría toda factura a fuera
  de línea mientras el SIN tarde ~32 s.
