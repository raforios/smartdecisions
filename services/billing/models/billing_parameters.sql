-- billing_parameters: generated from docs/parametros.md with
-- tools/seeds/seed_service_parameters.py --sql. Applied with psql.
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_EXPIRY_ALERT_DAYS', 'NUMBER', '60', 'Días antes del vencimiento desde los que un lote entra en la alerta del mostrador')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_TOP_ROWS', 'NUMBER', '5', 'Filas de un ranking del tablero')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_LIST_ROWS', 'NUMBER', '10', 'Filas de un listado del tablero')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_OFFLINE_RETRY_MINUTES', 'NUMBER', '15', 'Minutos fuera de línea antes de volver a probar la comunicación con el SIN (la norma pide no más de dos horas)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_CUFD_HISTORY_DAYS', 'NUMBER', '7', 'Días que se guardan los CUFD reemplazados: las facturas manuales de contingencia se transcriben con el CUFD vigente al empezar la contingencia, hasta 72 horas después de superada')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_AMOUNT_DECIMALS', 'NUMBER', '2', 'Decimales de un importe de venta, caja, compra, devolución o tablero')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_VAT_RATE', 'NUMBER', '0.13', 'Tasa del IVA que la nota de crédito-débito aplica a lo devuelto (`montoEfectivoCreditoDebito`)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_RETURN_WINDOW_HOURS', 'LIST', '24 48', 'Plazos en horas, desde la venta, entre los que cada comercio elige el suyo para cambios y devoluciones; otro plazo es un desarrollo aparte (Rafael, 12-nov)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_RETURN_DEADLINE_MONTHS', 'NUMBER', '18', 'Meses desde la factura en que todavía se admite una nota de crédito-débito (RND 102100000011, art. 36)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_CANCELLATION_LAST_DAY', 'NUMBER', '9', 'Día del mes siguiente a la emisión hasta el que se anula una factura o una nota, o se revierte su anulación')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_CUFD_STRETCH_HOURS', 'NUMBER', '72', 'Horas que la norma extiende un CUFD vencido cuando el SIN no puede emitir el siguiente')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAX_DETAIL_LINES', 'NUMBER', '500', 'Líneas de detalle que admite una factura (tope del XSD del SIN)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAX_PACKAGE_INVOICES', 'NUMBER', '500', 'Facturas que lleva como máximo un paquete de contingencia (tope del SIN)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_TITLE', 'TEXT', 'FACTURA', 'Título de la factura en PDF')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_SUBTITLE', 'TEXT', '(Con Derecho a Crédito Fiscal)', 'Línea bajo el título de la factura en PDF')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_HEAD_OFFICE', 'TEXT', 'Casa Matriz', 'Lugar de emisión cuando la sucursal es la 0')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_BRANCH', 'TEXT', 'Sucursal N° %s', 'Lugar de emisión de una sucursal; %s es su número')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_POINT_OF_SALE', 'TEXT', 'No. Punto de Venta %s', 'Punto de venta; %s es su número')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_PHONE', 'TEXT', 'Teléfono: %s', 'Teléfono del comercio; %s es el número')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NIT', 'TEXT', 'NIT', 'Rótulo del NIT del emisor')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NUMBER', 'TEXT', 'FACTURA N°', 'Rótulo del número de factura')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_CUF', 'TEXT', 'CÓD. AUTORIZACIÓN', 'Rótulo del CUF')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_BUYER_NAME', 'TEXT', 'NOMBRE/RAZÓN SOCIAL:', 'Rótulo del nombre del comprador')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_BUYER_DOCUMENT', 'TEXT', 'NIT/CI/CEX:', 'Rótulo del documento del comprador')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_BUYER_CODE', 'TEXT', 'COD. CLIENTE:', 'Rótulo del código de cliente')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_ISSUED_AT', 'TEXT', 'FECHA DE EMISIÓN:', 'Rótulo de la fecha de emisión')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_ANONYMOUS', 'TEXT', 'S/N', 'Nombre impreso cuando el comprador no dio el suyo')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_CANCELLED', 'TEXT', 'ANULADA', 'Marca de una factura anulada')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_DETAIL', 'TEXT', 'DETALLE', 'Rótulo del detalle')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_SUBTOTAL', 'TEXT', 'SUBTOTAL Bs', 'Rótulo del subtotal')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_DISCOUNT', 'TEXT', 'DESCUENTO Bs', 'Rótulo del descuento')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_TOTAL', 'TEXT', 'TOTAL Bs', 'Rótulo del total')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_GIFT_CARD', 'TEXT', 'MONTO GIFT CARD Bs', 'Rótulo del monto en gift card')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_TO_PAY', 'TEXT', 'MONTO A PAGAR Bs', 'Rótulo del monto a pagar')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_TAX_BASE', 'TEXT', 'IMPORTE BASE CRÉDITO FISCAL Bs', 'Rótulo del importe base del crédito fiscal')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_IN_WORDS', 'TEXT', 'Son: %s %s/100 Bolivianos', 'El total en letras; el primer %s son las palabras, el segundo los centavos')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_LAW', 'TEXT', 'ESTA FACTURA CONTRIBUYE AL DESARROLLO DEL PAÍS, EL USO ILÍCITO SERÁ SANCIONADO PENALMENTE DE ACUERDO A LEY', 'Frase legal de toda factura')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_ONLINE_LEGEND', 'TEXT', '"Este documento es la Representación Gráfica de un Documento Fiscal Digital emitido en una modalidad de facturación en línea"', 'Leyenda de una factura emitida en línea (RND 102100000011)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_OFFLINE_LEGEND', 'TEXT', '"Este documento es la Representación Gráfica de un Documento Fiscal Digital emitido fuera de línea, verifique su envío con su proveedor o en la página web www.impuestos.gob.bo"', 'Leyenda de una factura emitida fuera de línea (RND 102100000011)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_SENDER_NAME', 'TEXT', 'SmartBilling - BearSoft', 'Nombre con el que sale el correo al comprador')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_INVOICE_SUBJECT', 'TEXT', 'Factura N° %s de %s', 'Asunto del correo con la factura; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_INVOICE_BODY', 'TEXT', 'Hola %s: adjuntamos la factura N° %s que te emitió %s, en PDF y en XML. Su código de autorización es %s y puedes verificarla en %s', 'Cuerpo del correo con la factura; %s son el comprador, el número, el comercio, el CUF y el enlace del SIN')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_CANCEL_SUBJECT', 'TEXT', 'Anulación de la factura N° %s de %s', 'Asunto del aviso de anulación; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_CANCEL_BODY', 'TEXT', 'Hola %s: %s anuló la factura N° %s con código de autorización %s. Motivo: %s', 'Cuerpo del aviso de anulación; %s son el comprador, el comercio, el número, el CUF y el motivo')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_ANONYMOUS', 'TEXT', 'cliente', 'Cómo se saluda al comprador que no dio su nombre')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_TITLE', 'TEXT', 'NOTA CRÉDITO - DÉBITO', 'Título de la Nota de Crédito-Débito en PDF y ticket (formato gráfico del SIN)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_NUMBER', 'TEXT', 'NOTA N°', 'Rótulo del número de la nota')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_NUMBER', 'TEXT', 'N° FACTURA:', 'Rótulo del número de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_DATE', 'TEXT', 'FECHA FACTURA:', 'Rótulo de la fecha de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_CUF', 'TEXT', 'N° AUTORIZACIÓN/CUF:', 'Rótulo del CUF de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_ORIGINAL', 'TEXT', 'DATOS FACTURA ORIGINAL', 'Rótulo del detalle de la factura original')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_ORIGINAL_TOTAL', 'TEXT', 'MONTO TOTAL ORIGINAL Bs', 'Rótulo del total de la factura original')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_RETURNED', 'TEXT', 'DATOS DE LA DEVOLUCIÓN O RESCISIÓN', 'Rótulo del detalle de lo devuelto')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_RETURNED_TOTAL', 'TEXT', 'MONTO TOTAL DEVUELTO Bs', 'Rótulo del total devuelto')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_PDF_NOTE_TAX_CREDIT', 'TEXT', 'MONTO EFECTIVO DÉBITO-CRÉDITO Bs', 'Rótulo del 13 % de lo devuelto')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_NOTE_SUBJECT', 'TEXT', 'Nota de crédito-débito N° %s de %s', 'Asunto del correo con la nota; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_NOTE_BODY', 'TEXT', 'Hola %s: adjuntamos la nota de crédito-débito N° %s que te emitió %s por la devolución de la factura N° %s, en PDF y en XML. Su código de autorización es %s y puedes verificarla en %s', 'Cuerpo del correo con la nota; %s son el comprador, el número, el comercio, el número de la factura, el CUF y el enlace del SIN')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_NOTE_CANCEL_SUBJECT', 'TEXT', 'Anulación de la nota de crédito-débito N° %s de %s', 'Asunto del aviso de anulación de una nota; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_NOTE_CANCEL_BODY', 'TEXT', 'Hola %s: %s anuló la nota de crédito-débito N° %s con código de autorización %s. Motivo: %s', 'Cuerpo del aviso de anulación de una nota; %s son el comprador, el comercio, el número, el CUF y el motivo')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_REVERSAL_SUBJECT', 'TEXT', 'Reversión de la anulación de la %s N° %s de %s', 'Asunto del aviso de reversión; %s son el documento, el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_REVERSAL_BODY', 'TEXT', 'Hola %s: %s revirtió la anulación de la %s N° %s con código de autorización %s. El documento vuelve a ser válido.', 'Cuerpo del aviso de reversión; %s son el comprador, el comercio, el documento, el número y el CUF')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_KIND_INVOICE', 'TEXT', 'factura', 'Cómo nombra el aviso de reversión a una factura')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_MAIL_KIND_NOTE', 'TEXT', 'nota de crédito-débito', 'Cómo nombra el aviso de reversión a una nota de crédito-débito')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_SALES_INVOICED', 'TEXT', '4.1.01', 'Cuenta de FINANCE de las ventas de productos con factura (Rafael, 6-nov-2026)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_SERVICES_INVOICED', 'TEXT', '4.1.03', 'Cuenta de FINANCE de las ventas con factura de productos de unidad «Servicio»')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_SALES_UNINVOICED', 'TEXT', '4.1.05', 'Cuenta de FINANCE de las ventas de productos sin factura (nota interna)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_SERVICES_UNINVOICED', 'TEXT', '4.1.07', 'Cuenta de FINANCE de las ventas sin factura de productos de unidad «Servicio»')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_RETURNS', 'TEXT', '4.1.04', 'Cuenta de FINANCE de las devoluciones (notas de crédito-débito)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_PURCHASES_INVOICED', 'TEXT', '5.1.02', 'Cuenta de FINANCE de las compras con número de factura')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_PURCHASES_UNINVOICED', 'TEXT', '5.1.05', 'Cuenta de FINANCE de las compras sin número de factura')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_OPENING_INVENTORY', 'TEXT', '5.1.01', 'Cuenta de FINANCE del inventario inicial del mes: el final del mes anterior')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_CLOSING_INVENTORY', 'TEXT', '5.1.04', 'Cuenta de FINANCE del inventario final del mes, que se resta en el costo de ventas')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value_type, value, description)
VALUES ('BILLING_FINANCE_INVENTORY', 'TEXT', '1.1.08', 'Cuenta de FINANCE del inventario de mercaderías del balance al cierre del mes')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
