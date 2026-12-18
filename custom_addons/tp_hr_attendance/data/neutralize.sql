-- Neutralize direct device gateway & face biometric vault in non-production / DEV databases
UPDATE tp_nguon_cham_cong
   SET live_enabled = false,
       state = CASE WHEN kind = 'enti_api' THEN 'retired' ELSE 'paused' END,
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
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_name = 'tp_du_lieu_khuon_mat'
    ) THEN
        UPDATE tp_du_lieu_khuon_mat
           SET photo_sha256 = NULL,
               has_stored_photo = false,
               sync_state = 'unverified',
               last_error = 'Đã vô hiệu hóa ảnh sinh trắc khi sao chép sang môi trường phát triển.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_name = 'tp_anh_khuon_mat_bao_ve'
    ) THEN
        DELETE FROM tp_anh_khuon_mat_bao_ve;
    END IF;
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_name = 'tp_tac_vu_khuon_mat'
    ) THEN
        UPDATE tp_tac_vu_khuon_mat
           SET state = 'cancelled',
               error_message = 'Hủy tự động khi sao chép sang môi trường phát triển.'
         WHERE state IN ('queued', 'sent', 'device_acked', 'verifying');
    END IF;
END $$;

DELETE FROM ir_config_parameter
 WHERE key IN (
     'tp_hr_attendance.enti_phone',
     'tp_hr_attendance.enti_password',
     'tp_hr_attendance.enti_app_key',
     'tp_hr_attendance.enti_token',
     'tp_hr_attendance.enti_secret'
 );
