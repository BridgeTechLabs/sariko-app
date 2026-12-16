begin;
-- G27 menu import row cap (20261216180000_menu_import_max_rows.sql, flow 20261216-menu-excel T239): the key is there and
-- is a whole number > 0; running the migration twice keeps one row.
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261216180000_menu_import_max_rows.sql
\ir ../../backend/supabase/migrations/20261216180000_menu_import_max_rows.sql

-- Admins may change it on DEV, so check presence and sign only; the default (500) lives in the migration.
select pg_temp.expect('setting: 1 key, positive whole number', 1::bigint, (select count(*) from public.admin_settings
  where key = 'menu_import_max_rows'
    and jsonb_typeof(value) = 'number' and (value #>> '{}')::numeric > 0 and (value #>> '{}')::numeric % 1 = 0));

rollback;
