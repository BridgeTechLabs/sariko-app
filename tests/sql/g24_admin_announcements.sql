begin;
-- G24 admin announcements (20261212210000_admin_announcements.sql, flow 20261212-admin-announcements wave B): the checks
-- hold, a signed-in app user reads none of it (RLS, no policy), the three settings are there.
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261212210000_admin_announcements.sql
\ir ../../backend/supabase/migrations/20261212210000_admin_announcements.sql

insert into public.admin_announcements (audience, title_en, body_en, title_vi, body_vi, url, actor, people, devices)
values ('buyers', 'TEST', 'TEST', 'TEST', 'TEST', '/home', 'TEST admin', 1, 1);
select pg_temp.expect('kind defaults to promo', 'promo'::text,
  (select kind from public.admin_announcements where actor = 'TEST admin'));

set local role authenticated;
select count(*) as g24_seen from public.admin_announcements \gset
reset role;
select pg_temp.expect('RLS: authenticated sees 0 rows', 0::bigint, :g24_seen::bigint);

select pg_temp.expect_error('audience check', $$insert into public.admin_announcements (audience, title_en, body_en, title_vi,
  body_vi, url, actor, people, devices) values ('admins', 'T', 'T', 'T', 'T', '/home', 'TEST admin', 0, 0)$$,
  '%admin_announcements_audience_check%');
select pg_temp.expect_error('kind check', $$insert into public.admin_announcements (kind, audience, title_en, body_en, title_vi,
  body_vi, url, actor, people, devices) values ('service', 'buyers', 'T', 'T', 'T', 'T', '/home', 'TEST admin', 0, 0)$$,
  '%admin_announcements_kind_check%');

-- Admins change these on DEV, so check presence and sign only; the defaults (1, 8, 21) live in the migration.
select pg_temp.expect('settings: 3 keys, all positive', 3::bigint, (select count(*) from public.admin_settings
  where key in ('announcement_promo_max_per_day', 'announcement_send_from_hour', 'announcement_send_until_hour')
    and jsonb_typeof(value) = 'number' and (value #>> '{}')::numeric > 0 and (value #>> '{}')::numeric % 1 = 0));

rollback;
