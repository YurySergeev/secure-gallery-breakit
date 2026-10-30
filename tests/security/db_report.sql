-- Database report: tables, what the app account can do, and the rules the database enforces.
-- Read-only. Run it after database/schema.sql and database/seed.sql are loaded (see docs/testing.md):
--
--   docker cp tests/security/db_report.sql pgtest:/tmp/report.sql
--   docker exec pgtest psql -U postgres -q -f /tmp/report.sql
--
-- Keep this file out of database/: Postgres runs every .sql file there on first start.
\pset footer off

\echo
\echo '== Tables and row counts =='
SELECT 'audit_logs' AS "table", count(*) AS "rows" FROM audit_logs
UNION ALL SELECT 'gallery_events', count(*) FROM gallery_events
UNION ALL SELECT 'person_state',   count(*) FROM person_state
UNION ALL SELECT 'persons',        count(*) FROM persons
UNION ALL SELECT 'rooms',          count(*) FROM rooms
UNION ALL SELECT 'sessions',       count(*) FROM sessions
UNION ALL SELECT 'users',          count(*) FROM users;

\echo '== What the app account (gallery_app) can do =='
SELECT c.relname AS "table",
       CASE WHEN has_table_privilege('gallery_app', c.oid, 'SELECT') THEN 'yes' ELSE '-' END AS "read",
       CASE WHEN has_table_privilege('gallery_app', c.oid, 'INSERT') THEN 'yes' ELSE '-' END AS "add",
       CASE WHEN has_table_privilege('gallery_app', c.oid, 'UPDATE') THEN 'yes' ELSE '-' END AS "change",
       CASE WHEN has_table_privilege('gallery_app', c.oid, 'DELETE') THEN 'yes' ELSE '-' END AS "delete"
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY c.relname;

\echo '== Rules the database enforces =='
SELECT conrelid::regclass AS "table",
       conname AS "rule",
       CASE contype WHEN 'c' THEN 'check' ELSE 'unique' END AS "type"
FROM pg_constraint
WHERE connamespace = 'public'::regnamespace AND contype IN ('c', 'u')
UNION ALL
SELECT i.tablename::regclass, i.indexname, 'unique'
FROM pg_indexes i
WHERE i.schemaname = 'public' AND i.indexdef LIKE 'CREATE UNIQUE INDEX%'
  AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conname = i.indexname)
ORDER BY 1, 2;
