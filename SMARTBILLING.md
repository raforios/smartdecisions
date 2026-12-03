# SmartBilling

> Estado del producto, decisiones vigentes y lo que falta. Se lee al retomar
> SmartBilling. Las reglas técnicas viven en `CLAUDE.md`; el detalle técnico,
> en `services/billing/README.md` y `docs/siat/SIAT.md`. Es independiente de
> SmartDecisions: no se mezclan ni se condicionan (Rafael, 26-oct-2026).

## Producto

Facturación y punto de venta para comercios en Bolivia, como SaaS de
BearSoft, con las farmacias como primer vertical. Se vende solo o junto a
SmartDecisions.

- **Backend:** BILLING (FastAPI sobre Lambda, PostgreSQL desde el 10-nov-2026).
- **Portal:** `portal/billing/` en `smartbilling.bearsoft.com.bo` (bucket
  `bearsoft-smartbilling-portal`, CloudFront `EWVWU4A03ZZ4Z`).
- **SIN:** facturación electrónica en línea, modalidad computarizada, contra el
  ambiente piloto. Sistema autorizado "sistema.SmartBilling", estado EN
  PRUEBAS, con el NIT de Rafael, 4746720010.

## Finalizado (desplegado y probado en vivo contra el piloto)

- Mostrador, caja y egresos, recepción por lotes (PEPS y vencimientos),
  catálogo, ventas, tablero.
- Facturación: emisión en línea, anulación hasta el día 9 del mes siguiente,
  QR, ticket con la representación gráfica, interruptor en Configuración.
- Maestro de clientes con su NIT o CI.
- Frontend igual al de SmartDecisions sobre `portal/common/` (9-nov).
- Contingencia automática fuera de línea: paquetes al SIN y regla programada
  cada 5 minutos (`billing-siat-contingency`).
- Pagos combinados con su código del SIN; QR separado en transferencia
  bancaria (7) y billetera móvil (32).
- Factura por correo (PDF + XML) desde `facturas@bearsoft.com.bo`, reenvío
  desde Ventas y aviso de anulación al comprador.
- Facturas manuales de contingencia (CAFC): registro del CAFC, transcripción y
  envío; historial de CUFD de 7 días. **Desplegado, sin probar en el piloto.**

## Desplegado el 3-nov-2026 y probado con el SIN

Rafael, 11-nov-2026: «el SIN estaba terminado incluidas las pruebas, solo
las contingencias eran el problema».

- **Devoluciones con Nota de Crédito-Débito** (documento sector 24): botón
  «Devolución» en Ventas sobre una factura aceptada; la nota va al SIN sólo
  en línea y, aceptada, todo vuelve al estado inicial (las unidades a sus
  lotes, el efectivo sale de la caja como «Devolución al cliente», el resto
  de los medios en proporción). El comprador la recibe impresa y por correo
  como la factura (formato gráfico del SIN). Se anula hasta el día 9 del mes
  siguiente mientras la caja de la devolución esté abierta. El tablero cuenta
  cada venta neta de lo devuelto. Probado contra el SIN simulado; BILLING y
  el portal desplegados y comprobados el 3-nov.
- Pruebas de controlador de todos los endpoints de BILLING.
- **Reversión de la anulación** de una factura o de una nota de
  crédito-débito, una sola vez, hasta el día 9 del mes siguiente a la
  emisión; lo revertido no se vuelve a anular y el comprador recibe el aviso
  por correo. La venta vuelve a sacar sus unidades y a contar en su caja; la
  nota devuelve sus unidades y su efectivo vuelve a salir de la caja. Sólo
  con la caja de la operación abierta. Una venta con devoluciones vigentes no
  se anula: primero se anulan sus notas. Botón «Revertir anulación» en
  Ventas. BILLING y el portal desplegados y comprobados el 3-nov.

## Estado actual

**Retomado el 3-nov-2026** como fase 12.0 del plan único (terminar
SmartBilling), con el NIT y el CAFC de Rafael. Estuvo en pausa desde el
30-oct.

**Con el SIN sólo quedan las contingencias** (Rafael, 11-nov): la
facturación en línea, la anulación, las notas y la reversión están probadas;
lo pendiente es la contingencia con el SIN, a la espera de lo que Rafael
consulta allá (el CAFC, «PROCESO MASIVO» en la solicitud y lo demás que haga
falta). Lo que necesite
más información del SIN no se programa hasta tenerla. La reversión de la
anulación (factura y nota) está aprobada en su versión mínima: una sola vez,
hasta el día 9 del mes siguiente, con el stock disponible y la caja de la
venta o de la devolución abierta; aviso al comprador por correo.

- **Correo:** el dominio está verificado en SES y la cuenta salió del
  sandbox el 5-nov-2026 (caso 179319997000226; comprobado en AWS:
  `ProductionAccessEnabled`, 50.000 correos al día, 14 por segundo): el
  correo ya le llega a un comprador real.
- **Modelo relacional en PostgreSQL** (pasos en `docs/billing/modelo_datos_tecnico.md`
  §0; avance en `docs/smartdecisions/plan.md` 12.1): hechos 1 a 4 —tienda y
  configuración, catálogo y proveedores, stock y kárdex, cajas y clientes,
  SIAT, ventas con factura, notas de crédito, contingencias manuales y
  paquetes, venta a crédito con cuotas y cobros— y el 5 (la venta se guarda
  antes de facturar; una factura rechazada se emite de nuevo) y el 6
  (compras con proveedor registrado, órdenes por el mínimo recibidas por
  partes, compra a crédito) y el 7 (egresos con boleta y categoría, la caja
  sin movimientos propios, la compra pagada al contado con su egreso y el
  pago de cuotas de las cuentas por pagar) y el 7c (21-nov: la orden de compra
  con fecha de entrega y plan de pagos, las boletas de pago con sus estados,
  la apertura de caja bloqueada por lo vencido y los tipos de egreso que
  exigen factura) y el 5b (21-nov: plazo de 24 o 48 horas con sus dos
  interruptores, producto fallado con ajuste DEFECT, cambio con la factura
  anulada y una nueva, devolución parcial de una nota interna) y el 8
  (22-nov: el resto del SIAT sobre las tablas nuevas, sin la capa de
  transición) y el 9 (22-nov: el portal sobre el API nuevo —Configuración,
  Caja, Compras, Ventas y Catálogo—, en código).
- **Desplegado al día el 30-nov** (Rafael): incluye el boilerplate partido
  en `core/` (`fadd5601`) y la siembra de parámetros al arrancar
  (`1e0d5a76`). Sin despliegues pendientes.
- **Desplegado el 24-nov:** backend sobre PostgreSQL (las tablas las crea
  el servicio al arrancar) y portal publicado; la configuración de The
  Pharma ya está guardada. **Recorrido en vivo del paso 9 hecho el 25-nov**
  con The Pharma: proveedores y sus tipos, catálogo, caja, recepción C-000001,
  nota A-000001, kárdex, cierre con diferencia 0, Cajas y Tablero. Arreglado
  en el camino: la recepción respondía 500 (log con un campo que ya no
  existe), el ticket mostraba la forma de pago en código y el kárdex el id del
  lote en vez de su código. **Paso 10 hecho el 25-nov:** los envíos a
  COMMERCIAL (ventas, productos, compras, stock) y a FINANCE llegan, y los
  cobros de las ventas a crédito viajan como una foto que reemplaza a la
  anterior (`/collections/live`), con el pago inicial incluido y también
  vacía, para que COMMERCIAL sea reflejo de BILLING. Probado en vivo con la
  nota A-000002 (Bs 20 al contado y Bs 40 en dos cuotas): venta, cobro de una
  cuota y su anulación, y en cada paso COMMERCIAL guardó la foto nueva y borró
  la anterior. Arreglado en el camino: tres acciones de auditoría pasaban los
  15 caracteres de EVENTS y la anulación de un cobro quedaba sin registro.
  **Paso 11 probado el 25-nov contra el piloto**, con token delegado nuevo
  (el anterior daba «API KEY NO VALIDO»): catálogos sincronizados; factura
  1 (A-000003) aceptada, anulada y revertida; nota de crédito-débito 1
  aceptada, anulada y revertida; fuera de línea con facturas 2 y 3, evento
  significativo 10086593 y paquete validado, las dos aceptadas. Queda abierto:
  la recepción (factura, nota, paquete) tarda ~32 s y API Gateway corta a los
  30 s, así que el portal muestra error aunque el SIN aceptó (riesgo de
  duplicar la venta). Medido en la NAT con tcpdump: el pedido sale entero en
  0,1 s y el SIN tarda 31,9 s en contestar; en octubre contestaba en 0,8 s.
  Medido otra vez el 26-nov (A-000008): 31,8 s, igual. **Siguiente,
  aprobado y en pausa hasta cerrar lo del WMS:** emitir en dos tiempos (el
  cobro responde enseguida, el envío al SIN corre en otra invocación y el
  portal consulta el estado; el ticket se imprime con el resultado, porque
  la tercera leyenda cambia entre en línea y fuera de línea); lo mismo para
  la nota de crédito y «Reintentar envío ahora» (los tres hechos en código
  el 30-nov, ver «Pendiente»). `SIAT_TIMEOUT_SECONDS` queda en 30: bajarlo mandaría toda factura a
  fuera de línea mientras el SIN tarde 32 s. Los códigos del SIN de cada
  producto ya se eligen en el Catálogo.

## Pendiente para retomar

**Primero, al terminar el WMS** (Rafael, 27-nov-2026), en este orden:

- **Emitir en dos tiempos** (aprobado; Rafael, 30-nov: «igual es una buena
  cosa hacer en 2 tiempos porque si el SIN es intermitente podría fallar en
  cualquier momento»). El 30-nov el SIN tardó otra vez 32,6 s en recibir la
  factura 7 (venta A-000009). **Ventas hecho en código** (commit del 30-nov,
  falta que Rafael despliegue BILLING; la cola
  `billing-invoice-requests.fifo` ya está creada con su disparador y el
  `.env` tiene `BILLING_INVOICE_QUEUE_URL`): la venta responde con la
  factura numerada y PENDING, el envío corre desde la cola en
  `POST /sales/{id}/invoice/submit` (bloquea la venta, nunca envía dos
  veces); sin SIN, fuera de línea con el mismo número; rechazada, REJECTED;
  el correo sale al quedar válida; una PENDING no se anula ni se reenvía.
  Lo mismo en el cambio y en «Emitir de nuevo». El portal espera la
  respuesta del SIN (hasta un minuto) antes de imprimir, y en Ventas una
  factura que quedó PENDING tiene «Enviar al SIN». **Notas de crédito en
  dos tiempos, hecho en código** (Rafael, 30-nov: opción A): la devolución
  se registra al instante (unidades a sus lotes, dinero al comprador) y la
  nota queda numerada y PENDING; el envío corre desde la misma cola, en la
  misma fila de la farmacia, en `POST /sales/{id}/returns/{nota}/submit`.
  Aceptada, se manda por correo; rechazada, REJECTED con la devolución en
  pie y «Emitir de nuevo» (`/reissue`: mismo número, CUF nuevo); sin SIN,
  queda PENDING para «Enviar al SIN» a mano, sin trabar la fila de
  facturas. Una nota PENDING o REJECTED no se anula. Toda nota que no está
  anulada cuenta en caja, stock, finanzas y cuentas por cobrar. El motivo
  del rechazo se guarda tal cual en `billing_credit_note_messages` (Rafael,
  1-dic: «es importante tener el registro») y el portal lo muestra en la
  lista de devoluciones. Si el SIN rechaza por el CUFD (1003) o
  por el CUF armado con él (1002), «Emitir de nuevo» (factura o nota) pide
  primero un CUFD nuevo (Rafael, 1 y 2-dic). **La conexión al SIN se
  reintenta** (Rafael, 2-dic): el piloto deja sin contestar parte de las
  conexiones desde AWS (2 de 5 desde la NAT, ninguna desde Bolivia); cada
  llamada espera `SIAT_CONNECT_TIMEOUT_SECONDS` (5) para conectar y
  reintenta `SIAT_CONNECT_RETRIES` (2) veces sólo la conexión —lo que
  conectó nunca se reenvía—; la respuesta sigue sin límite porque una
  recepción tarda ~30 s. Hasta ahora `SIAT_TIMEOUT_SECONDS` sólo regía la
  lectura del WSDL.
  **«Reintentar envío ahora» en segundo plano, hecho en código** (Rafael,
  30-nov): pedido a mano, va a la misma cola y corre desde ahí; el portal
  mira el estado cada 5 s hasta tres minutos. BILLING desplegado y portal
  publicado el 1-dic. Probado en vivo el 1-dic: venta A-000010 y nota 2
  salieron por la cola, el SIN las rechazó por 1003 (su CUFD no era el
  guardado) y el motivo quedó registrado. El 1-dic a las 23:16 la factura 8,
  emitida de nuevo, salió fuera de línea (el SIN no tomó la conexión) y la
  contingencia la mandó sola a las 23:56: validada. La nota 2 quedó PENDING
  y, enviada a mano a las 07:44 del 2-dic, el SIN la rechazó por 935 (fecha
  de envío 7,6 h después de la emisión; tolera 5 min). **Causa de fondo,
  corregida y desplegada el 2-dic:** en dos tiempos, la `fechaEnvio` era
  la de emisión; ahora es el momento del envío (factura y nota). La nota 2,
  emitida de nuevo el 3-dic tras el despliegue, fue aceptada.
  **La nota fuera de línea no existe en el SIN** (probado contra el piloto
  el 3-dic, venta A-000011): `recepcionDocumentoAjuste` con `codigoEmision`
  2 responde «916: EL PARAMETRO TIPO DE EMISION ES INVALIDO Tipo de emisión
  esperado 1, enviado 2», y `ajuste.wsdl` no tiene recepción por paquete.
  Lo aprobado el 2-dic (emitirla fuera de línea y que la contingencia la
  mande) no se puede hacer; `docs/siat/SIAT.md` («Sólo en línea») es
  correcto. Hoy una nota sin SIN queda PENDING y se envía a mano o se emite
  de nuevo, siempre en línea. La nota 3 de la prueba se emitió de nuevo en
  línea y fue aceptada.
- **COMMERCIAL y FINANCE a PostgreSQL.** Lo decidido el 10-nov para los
  cuatro servicios transaccionales (`CLAUDE.md` §4): hoy sólo WMS y BILLING
  están en la instancia RDS compartida; COMMERCIAL y FINANCE siguen en
  DynamoDB (datos y parámetros). Sus bases y usuarios `commercial` y
  `finance` ya existen en la instancia. COMMERCIAL es el reflejo de BILLING
  por la cola SQS (ventas, productos, compras, stock) y FINANCE recibe lo
  suyo: con transacciones, una venta y sus líneas entran enteras o no
  entran. Al pasar, toman la siembra de parámetros al arrancar
  (`seed_service_parameters`, igual que WMS y BILLING) y sus migraciones con
  Alembic.

1. **CAFC del piloto** con el NIT de Rafael. Antes de pedirlo afuera, releer todos
   los manuales y PDFs que ya tenemos. Rafael irá al SIN la semana del 2-nov.
   Con el CAFC, probar la transcripción y el envío en el piloto.
3. **Pruebas de certificación fase I** del SIN (`docs/siat/SIAT.md`, sección
   de la fase I).
4. **Ideas aprobadas, sin fecha:** factura por WhatsApp, Libro de Ventas del
   SIN para el contador, aviso de CUFD y certificado por vencer.
6. **Proveedores y pedidos** (Rafael, 04-oct, nunca programado): «puede
   recibir por partes y quedar pendientes»; recibir sin pedido previo: «sí»;
   producto–proveedor: «debemos mantener el registro de todo». Rafael, 2-nov:
   «esto debemos terminar». También lo usa el chat (`idea/plan_chat.md`, 6.2).
   Desde el 9-nov es parte del «flujo mínimo del comercio» del plan
   (`docs/smartdecisions/plan.md`, 12.1), con venta fraccionada, inventario
   inicial, ajustes, kárdex y crédito en cuotas.
7. **Traspaso entre sucursales** (Rafael, 04-oct): «algunas empresas tienen 2
   sucursales y pueden tener exceso de inventario en una y desean llevar a la
   otra para tener disponibilidad, no lo compliques».
8. **Lo común a todos los rubros** (plan de rubros, 10-oct): marca y
   categoría en el producto (corregido el 8-nov con Rafael: el
   «Laboratorio» es el **fabricante**, ni la marca —el nombre comercial,
   opcional— ni el proveedor —a quién se le compra, en cada compra—; la
   categoría ya está desde el 8-nov; «Requiere
   receta» queda como rasgo de farmacia) y el vendedor en la venta.
9. **SmartBilling → SmartDecisions:** ventas emitidas y transcritas, y
   productos, desplegados y probados en vivo el 6-nov por la cola FIFO
   `commercial-live-requests.fifo` (interruptor «Enviar a SmartDecisions» en
   Configuración, apagado por defecto); unidad en catálogo cerrado.
   Anulaciones, devoluciones y sus reversiones también llegan, desplegadas
   el 6-nov; en vivo sólo se probó anular una nota interna (las demás
   necesitan el SIN, en pausa).
10. **Máscaras por rubro, sin fecha:** farmacia (la de hoy), comida rápida en
    sala (mesas, combos, comanda; la producción queda fuera) y los demás
    rubros (ferretería, librería, minimercado, ropa), cada uno definido con
    Rafael antes de programarse.

El orden de trabajo vive en el plan único,
`docs/smartdecisions/plan.md` (fase 12).

## Decisiones vigentes

- **Cambios y devoluciones** (Rafael, 12-nov-2026; reemplaza la regla del
  11-nov sobre devolver una venta a crédito). Son una realidad de cada
  comercio, no un caso general: muchos no los aceptan o los limitan por
  tiempo.
  1. Hay un plazo, el mismo para cambios y devoluciones: cada comercio elige
     entre **24 o 48 horas** en su configuración (Rafael, 12-nov-2026);
     pasado el plazo no hay devolución ni cambio. Otro plazo sólo con un
     desarrollo que el comercio pague.
  2. Un cambio de productos es por el valor exacto, o el cliente paga la
     diferencia para llevarse otro producto o varios por el mismo valor o
     más; nunca menos. La diferencia se paga al contado, por cualquier
     medio, nunca en cuotas (Rafael, 21-nov-2026: en una venta al contado
     no hay cuotas).
  3. **Una venta a crédito no tiene devoluciones ni cambios** (Rafael,
     21-nov-2026; reemplaza la excepción del valor exacto). No se dan tantas
     ventajas a quien compra a crédito: hace su pedido y lo confirma antes de
     retirarlo; mientras no lo retire se cambia lo que quiera, y una vez
     retirado ya no hay cambios ni devoluciones.
  4. Las reglas las fija BearSoft como dueño del SaaS. Un cliente con reglas
     distintas se evalúa por tiempo y costo de desarrollo: muchas reglas
     cambian de un comercio a otro, pero BearSoft tiene una línea y los
     cambios se hacen cuando se soliciten (Rafael, 21-nov-2026).
  5. Cambios y devoluciones se habilitan o deshabilitan por comercio, con
     dos interruptores separados: más de uno no los usará.
  6. **Ante el SIN, un cambio** (Rafael, 21-nov-2026; reemplaza la nota de
     crédito-débito del 12-nov): los cambios son por montos similares y la
     factura sólo refleja el monto; los productos no son asunto del SIN. La
     factura se anula y se emite una nueva por el nuevo monto, con la
     anulación que ya existe. Sin factura, el cambio es una transacción
     simple en el stock y en la caja.
     **Regla de base del módulo de facturación** (Rafael, 21-nov-2026): al
     anular la factura es como si la venta no se hubiera realizado, pero la
     anulación lleva consigo la obligación del cliente de comprar algo por
     un monto similar, nunca menor; si es mayor, la diferencia a favor del
     comercio se acepta por cualquier medio de pago, y se emite una factura
     nueva como si fuera una venta nueva. Como la factura anulada es de un
     día determinado, el cambio va a ese día, y la diferencia se anota en la
     caja actual como sobrante de una venta modificada (Rafael, 22-nov-2026).
  7. **Un producto fallado** no es un cambio de los anteriores: el comercio
     está obligado a cambiarlo, no va al SIN, y la unidad fallada se da de
     baja del inventario por falla (qué se hace con ella se decide después).
     Se registra como un ajuste de inventario con motivo «falla»: sale la
     unidad fallada y sale la nueva que se entrega, sin documento ni
     movimiento de caja (Rafael, 12-nov-2026).

- **Egresos** (Rafael, 12-nov-2026; corrige decisiones propias del paso 7):
  1. Todo egreso lleva su **tipo** (EGRESO - PAGO PROVEEDOR, EGRESO - CAJA
     CHICA, EGRESO - SERVICIOS…): es lo que el código llama categoría, y el
     pago a un proveedor también lo lleva.
  2. La forma de pago es **efectivo por defecto**. Nada se recibe ni se paga
     sin una caja abierta vigente: compras, ventas y egresos ocurren dentro
     del periodo en que se atiende el negocio. Pagado por otro medio, igual
     se emite la boleta de egreso con esa forma de pago.
  3. Un egreso lleva su **comprobante**; si no, cualquiera podría sacar
     dinero y anularlo luego. Una compra hecha no se anula, ni el egreso que
     la pagó.
  4. Un egreso se anula sólo si el gasto no llegó a hacerse (el suministro
     de emergencia que no se encontró, el servicio que al final no se
     pagó). Con el pago hecho y la factura o el comprobante del gasto, no
     se anula (Rafael, 12-nov-2026).
  5. **Cómo se leen 3 y 4 juntas** (propuesta mía, confirmada por Rafael el
     20-nov-2026): el egreso se registra al sacar el dinero, con su boleta;
     el comprobante de quien recibió el pago se adjunta cuando lo hay, aunque
     sea después. Sin comprobante se puede anular (el gasto no se hizo y se
     devuelve el dinero); con su comprobante ya no. La compra y el egreso
     que la paga nunca se anulan. **Una caja se cierra sólo cuando todo
     cuadró**: ningún egreso suyo sin comprobante (Rafael, 20-nov-2026).
  6. **El comprobante es un dato, no un archivo** (Rafael, 21-nov-2026): la
     boleta de egreso es un registro simple con el motivo, el proveedor si
     corresponde y el número de la factura o el comprobante que entregan.
     Nada más.
  7. **Compras y egresos no son lo mismo** (Rafael, 21-nov-2026):
     - **Las compras son recurrentes y programadas.** El administrador ve en
       su tablero lo que hay que comprar para mantener el inventario y arma
       una orden de compra por proveedor registrado (su lista de compras de
       ese proveedor). Después de los acuerdos fuera del sistema (llamadas,
       pedidos), completa la orden con la fecha de entrega, los montos y si
       es al contado o a crédito: a crédito, el número de cuotas y el
       vencimiento de cada una. De ahí salen las boletas de pago.
     - **La orden se cierra con la entrega.** Al contado, el ciclo se cierra
       ahí: pasa de ABIERTA a PAGADA en el mismo flujo, el caso más simple.
       A crédito, las boletas entran en vigencia con la recepción y el
       cierre de la orden, y se cierran cuando corresponda.
     - **Estados de la boleta de pago:** cada día, al abrir la caja, se
       verifican los vencimientos y se da la alerta; una boleta vencida
       **por pagar** impide abrir la caja. El administrador puede abrirla
       pasando esas boletas a un **estado intermedio** (pago externo o
       similar): deja el efectivo o paga por su cuenta por otro medio. Si
       la boleta no se cierra ese día con el número de factura o recibo,
       vuelve a **por pagar** y al día siguiente es otra vez impedimento,
       hasta que se paga y se cierra, cumpliendo el ciclo de la orden.
     - **Quién pasa una boleta al estado intermedio** (Rafael,
       21-nov-2026): MANAGER y ADMIN. MANAGER administra cada cliente (el
       comercio); ADMIN es el administrador de la plataforma que habilita a
       los clientes.
     - **El regreso a por pagar lo controla el cierre de caja**, no la
       fecha (Rafael, 21-nov-2026): es el punto de control. Al cerrar, una
       alerta avisa qué boletas movidas en la mañana no se pagaron y que
       vuelven al estado inicial; es un recordatorio, y el administrador aún
       puede pagarlas en ese momento por QR o transferencia.
     - **La orden de compra es flexible al crearse** (Rafael, 21-nov-2026):
       se arma con lo que está en el mínimo o cerca, pero se puede incluir
       cualquier producto del catálogo aunque no esté en el mínimo, y
       excluir los que se quiera.
     - **Lo vencido y lo adeudado:** el administrador debe estar siempre al
       tanto de lo adeudado y de las cuentas por pagar.
     - **Los egresos de caja no tienen que ver con los proveedores:** son
       los pagos recurrentes que permiten operar el local (servicios,
       insumos de operación como papel, repuestos, transporte, técnicos).
       Se registran con un formulario. Cada **tipo** de egreso es
       configurable: los que requieren factura (luz, agua, gas, internet,
       telefonía; supermercado, librería, comida) y los que no la tienen
       (tienda de barrio, ambulante, transporte, técnicos), que llevan
       recibo o una justificación. El formulario exige los datos según el
       tipo.

- **Lo mínimo del modelo** (Rafael, 10-nov-2026): el comercio con sus datos
  propios y parametrizables; facturas con sus datos parametrizables;
  catálogo; inventario (catálogo + existencias); movimientos de inventario;
  sucursales con inventario propio; proveedores con características y tipos
  (una sola tabla, con tipo); clientes; ventas sobre el inventario que emiten
  facturas; compras; control de cajas; egresos.
- **Flujo mínimo del comercio** (Rafael, 10-nov-2026): 1) crear y configurar
  el negocio; 2) catálogo, proveedores e inventario inicial; 3) abrir caja;
  4) registrar ventas; 5) cada venta genera su salida en el kárdex; 6) el
  cliente se registra por NIT o CI, y la venta va con o sin factura según el
  cliente; 7) venta al contado (ingreso en caja) o al crédito (estado de
  cuenta, plan de pagos, cuenta por cobrar); 8) al stock mínimo se genera
  una orden de compra que se ajusta (proveedor, productos, cantidades);
  9) la recepción actualiza el inventario y crea el ingreso en el kárdex;
  10) compra al contado (egreso de caja) o al crédito (egreso y cuenta por
  pagar con plazos); 11) cierre de caja y conciliación diaria con boleta de
  egreso. Después: ventas en rutas y otros procesos, definidos antes.
  Modelo de datos en revisión: `docs/billing/modelo_datos_tecnico.md`.
- **La orden de compra es una lista de compras** (Rafael, 12-nov-2026): se
  va armando sin proveedor y después se elige el proveedor de preferencia
  para confirmarla. Se crea sola con el producto que baja de su mínimo (con
  lo que lo devuelve al mínimo, un borrador automático por sucursal) y
  también a mano aunque nada esté en el mínimo, por las temporadas de más
  venta. Se recibe sólo del proveedor elegido, sin productos que no pidió
  ni más de lo pendiente.
- **Proveedores registrados antes** (Rafael, 11-nov-2026): todo proveedor
  se registra con su NIT (obligatorio); el laboratorio de un producto y el
  proveedor de un pedido son siempre proveedores ya registrados, nunca se
  crean desde el producto o el pedido.
- El interruptor de facturación va en Configuración, apagado por defecto.
- El QR se genera en el backend (`segno`).
- El correo sale de BearSoft, no del comercio, porque es nuestro SaaS (Amazon
  SES). Los rebotes se cubren con la lista de supresión de SES hasta tener
  clientes.
- Los textos del PDF y del correo viven en `billing_parameters`: es la única
  excepción a la regla de "sin texto en el backend" (`CLAUDE.md` §6).
- Pagos con QR: transferencia bancaria si es de banco a banco; billetera móvil
  si es de una aplicación a la cuenta o al revés.
- Factura transcrita: descuenta stock y no entra en la caja; la diferencia se
  anota en la nota del cierre.
- Conseguir el CAFC le toca a cada contribuyente; en las pruebas, el
  contribuyente es BearSoft.
