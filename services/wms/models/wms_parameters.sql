-- wms_parameters: generated from docs/parametros.md with
-- tools/seeds/seed_service_parameters.py --sql. Applied with psql.
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_NEARLY_EMPTY_PCT', 'NUMBER', '25', 'Ocupación por volumen (%) por debajo de la cual un nivel se sugiere vaciar en otro que ya guarda algo')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_STOCK_WARNING_PCT', 'NUMBER', '20', 'Margen (%) sobre el stock mínimo dentro del cual un producto pasa a aviso (amarillo)')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_BRAND', 'TEXT', 'BEARSOFT', 'Estilo del portal (`BEARSOFT` o `VENDER`) de una empresa sin valor propio. La empresa que llega por VENDER lleva `VENDER` en `wms_client_parameters`')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_EXPIRY_WARNING_DAYS', 'NUMBER', '30', 'Días antes del vencimiento desde los que un lote guardado entra en «por vencer» de los indicadores; una empresa puede tener el suyo en `wms_client_parameters`')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_EXPIRY_GREEN_DAYS', 'NUMBER', '90', 'Días para vencer por encima de los cuales una ubicación se ve en verde en el plano de vencimientos; entre éste y WMS_EXPIRY_RED_DAYS, amarillo. Cada empresa guarda el suyo en `wms_client_parameters`')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_EXPIRY_RED_DAYS', 'NUMBER', '30', 'Días para vencer en o por debajo de los cuales una ubicación se ve en rojo en el plano de vencimientos (lo vencido también); cada empresa guarda el suyo en `wms_client_parameters`')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
