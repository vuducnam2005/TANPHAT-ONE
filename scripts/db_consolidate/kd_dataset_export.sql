-- DB-CONSOLIDATE-001: read-only export of the KD synthetic dataset registry before its removal.
-- Run with psql -At -v outdir=<dir without spaces>; COPY TO STDOUT redirected by \o to client-side CSV files. Store outside Git.
\set ON_ERROR_STOP on
SET default_transaction_read_only = on;
\set f_ds :outdir '/dataset.csv'
\set f_en :outdir '/entry.csv'
\set f_md :outdir '/ir_model_data.csv'
\set f_pa :outdir '/sample_partners_before.csv'
\set f_us :outdir '/sample_users.csv'
\o :f_ds
COPY (SELECT * FROM tp_bo_du_lieu_mau_kinh_doanh ORDER BY id) TO STDOUT WITH CSV HEADER;
\o
\o :f_en
COPY (SELECT * FROM tp_ban_ghi_du_lieu_mau_kinh_doanh ORDER BY id) TO STDOUT WITH CSV HEADER;
\o
\o :f_md
COPY (SELECT * FROM ir_model_data WHERE module IN (SELECT namespace FROM tp_bo_du_lieu_mau_kinh_doanh) ORDER BY id) TO STDOUT WITH CSV HEADER;
\o
\o :f_pa
COPY (SELECT p.id, p.name, p.active, p.write_date FROM res_partner p WHERE p.id IN (SELECT res_id FROM tp_ban_ghi_du_lieu_mau_kinh_doanh WHERE model = 'res.partner' AND owned) ORDER BY p.id) TO STDOUT WITH CSV HEADER;
\o
\o :f_us
COPY (SELECT u.id, u.login, u.active, u.partner_id FROM res_users u WHERE u.id IN (SELECT res_id FROM tp_ban_ghi_du_lieu_mau_kinh_doanh WHERE model = 'res.users' AND owned) ORDER BY u.id) TO STDOUT WITH CSV HEADER;
\o
SELECT 'exported', (SELECT count(*) FROM tp_bo_du_lieu_mau_kinh_doanh), (SELECT count(*) FROM tp_ban_ghi_du_lieu_mau_kinh_doanh),
       (SELECT count(*) FROM ir_model_data WHERE module IN (SELECT namespace FROM tp_bo_du_lieu_mau_kinh_doanh));
