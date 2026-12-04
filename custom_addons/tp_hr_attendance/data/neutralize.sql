-- Neutralize live ENTI attendance & employee photo sync in non-production databases
UPDATE tp_hr_attendance_source
   SET live_enabled = false,
       state = 'paused',
       credential_ref = NULL;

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
