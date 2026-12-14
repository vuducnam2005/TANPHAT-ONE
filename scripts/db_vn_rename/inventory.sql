-- DB-VN-RENAME-001 read-only inventory of public tables starting with tp_
-- Output: one JSON document. Works on PostgreSQL 16 and 18. No writes.
SET statement_timeout = '120s';
CREATE TEMP TABLE _inv_counts(tbl text primary key, n bigint);
DO $$
DECLARE r record; c bigint;
BEGIN
  FOR r IN SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname='public' AND c.relkind IN ('r','p') AND c.relname LIKE 'tp\_%' LOOP
    EXECUTE format('SELECT count(*) FROM public.%I', r.relname) INTO c;
    INSERT INTO _inv_counts VALUES (r.relname, c);
  END LOOP;
END $$;
SELECT json_build_object(
 'server_version', current_setting('server_version'),
 'database', current_database(),
 'captured_at', now(),
 'total_public_tables', (SELECT count(*) FROM pg_tables WHERE schemaname='public'),
 'db_size', pg_database_size(current_database()),
 'modules', (SELECT json_object_agg(name, json_build_object('state',state,'version',latest_version)) FROM ir_module_module WHERE name LIKE 'tp\_%'),
 'tables', (SELECT json_agg(t ORDER BY t->>'name') FROM (
   SELECT json_build_object(
     'name', c.relname,
     'rows', ic.n,
     'est_rows', c.reltuples::bigint,
     'heap', pg_relation_size(c.oid),
     'toast', COALESCE(pg_relation_size(c.reltoastrelid),0),
     'indexes_size', pg_indexes_size(c.oid),
     'total', pg_total_relation_size(c.oid),
     'columns', (SELECT json_agg(a.attname ORDER BY a.attnum) FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),
     'constraints', (SELECT json_agg(json_build_object('name',k.conname,'type',k.contype,'def',pg_get_constraintdef(k.oid)) ORDER BY k.conname) FROM pg_constraint k WHERE k.conrelid=c.oid),
     'indexes', (SELECT json_agg(i.relname ORDER BY i.relname) FROM pg_index x JOIN pg_class i ON i.oid=x.indexrelid WHERE x.indrelid=c.oid),
     'sequences', (SELECT json_agg(s.relname) FROM pg_depend d JOIN pg_class s ON s.oid=d.objid AND s.relkind='S' WHERE d.refobjid=c.oid AND d.deptype IN ('a','i')),
     'fk_in', (SELECT json_agg(json_build_object('from',cf.relname,'name',k.conname)) FROM pg_constraint k JOIN pg_class cf ON cf.oid=k.conrelid WHERE k.confrelid=c.oid AND k.contype='f'),
     'views', (SELECT json_agg(DISTINCT v.relname) FROM pg_depend d JOIN pg_rewrite rw ON rw.oid=d.objid JOIN pg_class v ON v.oid=rw.ev_class WHERE d.refobjid=c.oid AND v.oid<>c.oid)
   ) t
   FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN _inv_counts ic ON ic.tbl=c.relname
   WHERE n.nspname='public' AND c.relkind IN ('r','p')) s),
 'tp_views', (SELECT json_agg(c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('v','m') AND c.relname LIKE 'tp\_%'),
 'tp_sequences_all', (SELECT json_agg(c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='S' AND c.relname LIKE 'tp\_%'),
 'm2m_relation_fields', (SELECT json_agg(json_build_object('model',model,'field',name,'relation_table',relation_table,'module',(SELECT string_agg(d.module,',') FROM ir_model_data d WHERE d.model='ir.model.fields' AND d.res_id=f.id))) FROM ir_model_fields f WHERE ttype='many2many' AND relation_table LIKE 'tp\_%' OR (ttype='many2many' AND model LIKE 'tp.%')),
 'ir_model_relation', (SELECT json_agg(json_build_object('name',r.name,'module',m.name)) FROM ir_model_relation r JOIN ir_module_module m ON m.id=r.module WHERE r.name LIKE 'tp\_%'),
 'ir_model_constraint_tp', (SELECT count(*) FROM ir_model_constraint WHERE name LIKE 'tp\_%'),
 'tp_models', (SELECT json_agg(json_build_object('model',m.model,'transient',m.transient,'modules',(SELECT string_agg(DISTINCT d.module,',') FROM ir_model_data d WHERE d.model='ir.model' AND d.res_id=m.id)) ORDER BY m.model) FROM ir_model m WHERE m.model LIKE 'tp.%' OR m.model LIKE 'x_tp%')
);
