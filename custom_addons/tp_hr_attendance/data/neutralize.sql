-- Neutralize live ENTI attendance, direct device gateway & employee photo sync in non-production databases
UPDATE tp_nguon_cham_cong
   SET live_enabled = false,
       state = 'paused',
       credential_ref = NULL;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_name = 'tp_nguon_cham_cong' AND column_name = 'gateway_admin_url'
    ) THEN
        UPDATE tp_nguon_cham_cong
           SET gateway_admin_url = NULL,
               intake_paused = true;
    END IF;
END $$;

DELETE FROM ir_config_parameter
 WHERE key IN (
     'tp_hr_attendance.enti_phone',
     'tp_hr_attendance.enti_password',
     'tp_hr_attendance.enti_app_key'
 );

INSERT INTO ir_config_parameter (key, value)
VALUES ('tp_hr_attendance.enti_neutralized', 'True')
    ON CONFLICT (key) DO
       UPDATE SET value = 'True';
