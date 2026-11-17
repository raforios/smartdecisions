-- wms_parameters: generated from docs/parametros.md with
-- tools/seeds/seed_service_parameters.py --sql. Applied with psql.
INSERT INTO wms_parameters (code, value_type, value, description)
VALUES ('WMS_NEARLY_EMPTY_PCT', 'NUMBER', '25', 'Ocupación por volumen (%) por debajo de la cual un nivel se sugiere vaciar en otro que ya guarda algo')
ON CONFLICT (code) DO UPDATE SET value_type = excluded.value_type, value = excluded.value, description = excluded.description;
