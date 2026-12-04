-- Disable external AI gateway calls & clear any DB-resident AI keys in neutralized/dev databases
INSERT INTO ir_config_parameter (key, value)
VALUES ('tp_ai.enabled', 'False')
    ON CONFLICT (key) DO
       UPDATE SET value = 'False';

INSERT INTO ir_config_parameter (key, value)
VALUES ('tp_ai.neutralized', 'True')
    ON CONFLICT (key) DO
       UPDATE SET value = 'True';

DELETE FROM ir_config_parameter
 WHERE key IN ('tp_ai.api_key');
