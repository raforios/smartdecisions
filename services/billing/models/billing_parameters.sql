-- billing_parameters: generated from docs/parametros.md with
-- tools/seeds/seed_service_parameters.py --sql. Applied with psql.
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_EXPIRY_ALERT_DAYS', '60', 'Días antes del vencimiento desde los que un lote entra en la alerta del mostrador')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_TOP_ROWS', '5', 'Filas de un ranking del tablero')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_LIST_ROWS', '10', 'Filas de un listado del tablero')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_OFFLINE_RETRY_MINUTES', '15', 'Minutos fuera de línea antes de volver a probar la comunicación con el SIN (la norma pide no más de dos horas)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_CUFD_HISTORY_DAYS', '7', 'Días que se guardan los CUFD reemplazados: las facturas manuales de contingencia se transcriben con el CUFD vigente al empezar la contingencia, hasta 72 horas después de superada')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_AMOUNT_DECIMALS', '2', 'Decimales de un importe de venta, caja, compra, devolución o tablero')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_VAT_RATE', '0.13', 'Tasa del IVA que la nota de crédito-débito aplica a lo devuelto (`montoEfectivoCreditoDebito`)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_RETURN_DEADLINE_MONTHS', '18', 'Meses desde la factura en que todavía se admite una nota de crédito-débito (RND 102100000011, art. 36)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_CANCELLATION_LAST_DAY', '9', 'Día del mes siguiente a la emisión hasta el que se anula una factura o una nota, o se revierte su anulación')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_CUFD_STRETCH_HOURS', '72', 'Horas que la norma extiende un CUFD vencido cuando el SIN no puede emitir el siguiente')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAX_DETAIL_LINES', '500', 'Líneas de detalle que admite una factura (tope del XSD del SIN)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAX_PACKAGE_INVOICES', '500', 'Facturas que lleva como máximo un paquete de contingencia (tope del SIN)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_TITLE', '"FACTURA"', 'Título de la factura en PDF')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_SUBTITLE', '"(Con Derecho a Crédito Fiscal)"', 'Línea bajo el título de la factura en PDF')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_HEAD_OFFICE', '"Casa Matriz"', 'Lugar de emisión cuando la sucursal es la 0')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_BRANCH', '"Sucursal N° %s"', 'Lugar de emisión de una sucursal; %s es su número')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_POINT_OF_SALE', '"No. Punto de Venta %s"', 'Punto de venta; %s es su número')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_PHONE', '"Teléfono: %s"', 'Teléfono del comercio; %s es el número')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NIT', '"NIT"', 'Rótulo del NIT del emisor')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NUMBER', '"FACTURA N°"', 'Rótulo del número de factura')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_CUF', '"CÓD. AUTORIZACIÓN"', 'Rótulo del CUF')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_BUYER_NAME', '"NOMBRE/RAZÓN SOCIAL:"', 'Rótulo del nombre del comprador')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_BUYER_DOCUMENT', '"NIT/CI/CEX:"', 'Rótulo del documento del comprador')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_BUYER_CODE', '"COD. CLIENTE:"', 'Rótulo del código de cliente')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_ISSUED_AT', '"FECHA DE EMISIÓN:"', 'Rótulo de la fecha de emisión')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_ANONYMOUS', '"S/N"', 'Nombre impreso cuando el comprador no dio el suyo')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_CANCELLED', '"ANULADA"', 'Marca de una factura anulada')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_DETAIL', '"DETALLE"', 'Rótulo del detalle')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_SUBTOTAL', '"SUBTOTAL Bs"', 'Rótulo del subtotal')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_DISCOUNT', '"DESCUENTO Bs"', 'Rótulo del descuento')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_TOTAL', '"TOTAL Bs"', 'Rótulo del total')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_GIFT_CARD', '"MONTO GIFT CARD Bs"', 'Rótulo del monto en gift card')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_TO_PAY', '"MONTO A PAGAR Bs"', 'Rótulo del monto a pagar')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_TAX_BASE', '"IMPORTE BASE CRÉDITO FISCAL Bs"', 'Rótulo del importe base del crédito fiscal')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_IN_WORDS', '"Son: %s %s/100 Bolivianos"', 'El total en letras; el primer %s son las palabras, el segundo los centavos')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_LAW', '"ESTA FACTURA CONTRIBUYE AL DESARROLLO DEL PAÍS, EL USO ILÍCITO SERÁ SANCIONADO PENALMENTE DE ACUERDO A LEY"', 'Frase legal de toda factura')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_ONLINE_LEGEND', '"\"Este documento es la Representación Gráfica de un Documento Fiscal Digital emitido en una modalidad de facturación en línea\""', 'Leyenda de una factura emitida en línea (RND 102100000011)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_OFFLINE_LEGEND', '"\"Este documento es la Representación Gráfica de un Documento Fiscal Digital emitido fuera de línea, verifique su envío con su proveedor o en la página web www.impuestos.gob.bo\""', 'Leyenda de una factura emitida fuera de línea (RND 102100000011)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_SENDER_NAME', '"SmartBilling - BearSoft"', 'Nombre con el que sale el correo al comprador')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_INVOICE_SUBJECT', '"Factura N° %s de %s"', 'Asunto del correo con la factura; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_INVOICE_BODY', '"Hola %s: adjuntamos la factura N° %s que te emitió %s, en PDF y en XML. Su código de autorización es %s y puedes verificarla en %s"', 'Cuerpo del correo con la factura; %s son el comprador, el número, el comercio, el CUF y el enlace del SIN')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_CANCEL_SUBJECT', '"Anulación de la factura N° %s de %s"', 'Asunto del aviso de anulación; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_CANCEL_BODY', '"Hola %s: %s anuló la factura N° %s con código de autorización %s. Motivo: %s"', 'Cuerpo del aviso de anulación; %s son el comprador, el comercio, el número, el CUF y el motivo')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_ANONYMOUS', '"cliente"', 'Cómo se saluda al comprador que no dio su nombre')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_TITLE', '"NOTA CRÉDITO - DÉBITO"', 'Título de la Nota de Crédito-Débito en PDF y ticket (formato gráfico del SIN)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_NUMBER', '"NOTA N°"', 'Rótulo del número de la nota')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_NUMBER', '"N° FACTURA:"', 'Rótulo del número de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_DATE', '"FECHA FACTURA:"', 'Rótulo de la fecha de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_INVOICE_CUF', '"N° AUTORIZACIÓN/CUF:"', 'Rótulo del CUF de la factura que la nota ajusta')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_ORIGINAL', '"DATOS FACTURA ORIGINAL"', 'Rótulo del detalle de la factura original')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_ORIGINAL_TOTAL', '"MONTO TOTAL ORIGINAL Bs"', 'Rótulo del total de la factura original')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_RETURNED', '"DATOS DE LA DEVOLUCIÓN O RESCISIÓN"', 'Rótulo del detalle de lo devuelto')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_RETURNED_TOTAL', '"MONTO TOTAL DEVUELTO Bs"', 'Rótulo del total devuelto')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_PDF_NOTE_TAX_CREDIT', '"MONTO EFECTIVO DÉBITO-CRÉDITO Bs"', 'Rótulo del 13 % de lo devuelto')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_NOTE_SUBJECT', '"Nota de crédito-débito N° %s de %s"', 'Asunto del correo con la nota; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_NOTE_BODY', '"Hola %s: adjuntamos la nota de crédito-débito N° %s que te emitió %s por la devolución de la factura N° %s, en PDF y en XML. Su código de autorización es %s y puedes verificarla en %s"', 'Cuerpo del correo con la nota; %s son el comprador, el número, el comercio, el número de la factura, el CUF y el enlace del SIN')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_NOTE_CANCEL_SUBJECT', '"Anulación de la nota de crédito-débito N° %s de %s"', 'Asunto del aviso de anulación de una nota; %s son el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_NOTE_CANCEL_BODY', '"Hola %s: %s anuló la nota de crédito-débito N° %s con código de autorización %s. Motivo: %s"', 'Cuerpo del aviso de anulación de una nota; %s son el comprador, el comercio, el número, el CUF y el motivo')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_REVERSAL_SUBJECT', '"Reversión de la anulación de la %s N° %s de %s"', 'Asunto del aviso de reversión; %s son el documento, el número y el comercio')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_REVERSAL_BODY', '"Hola %s: %s revirtió la anulación de la %s N° %s con código de autorización %s. El documento vuelve a ser válido."', 'Cuerpo del aviso de reversión; %s son el comprador, el comercio, el documento, el número y el CUF')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_KIND_INVOICE', '"factura"', 'Cómo nombra el aviso de reversión a una factura')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_MAIL_KIND_NOTE', '"nota de crédito-débito"', 'Cómo nombra el aviso de reversión a una nota de crédito-débito')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_SALES_INVOICED', '"4.1.01"', 'Cuenta de FINANCE de las ventas de productos con factura (Rafael, 6-nov-2026)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_SERVICES_INVOICED', '"4.1.03"', 'Cuenta de FINANCE de las ventas con factura de productos de unidad «Servicio»')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_SALES_UNINVOICED', '"4.1.05"', 'Cuenta de FINANCE de las ventas de productos sin factura (nota interna)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_SERVICES_UNINVOICED', '"4.1.07"', 'Cuenta de FINANCE de las ventas sin factura de productos de unidad «Servicio»')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_RETURNS', '"4.1.04"', 'Cuenta de FINANCE de las devoluciones (notas de crédito-débito)')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_PURCHASES_INVOICED', '"5.1.02"', 'Cuenta de FINANCE de las compras con número de factura')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_PURCHASES_UNINVOICED', '"5.1.05"', 'Cuenta de FINANCE de las compras sin número de factura')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_OPENING_INVENTORY', '"5.1.01"', 'Cuenta de FINANCE del inventario inicial del mes: el final del mes anterior')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_CLOSING_INVENTORY', '"5.1.04"', 'Cuenta de FINANCE del inventario final del mes, que se resta en el costo de ventas')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
INSERT INTO billing_parameters (code, value, description)
VALUES ('BILLING_FINANCE_INVENTORY', '"1.1.08"', 'Cuenta de FINANCE del inventario de mercaderías del balance al cierre del mes')
ON CONFLICT (code) DO UPDATE SET value = excluded.value, description = excluded.description;
