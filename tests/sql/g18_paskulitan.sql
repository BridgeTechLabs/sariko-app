begin;
-- G18 campaign sign-ups (20261207110000_paskulitan_registrations.sql, flow 20261204-paskulitan TC-7, TC-19):
-- the migration runs twice, register_campaign stops at the cap and refuses a second row per account / normalised
-- email, and only service_role may call it (anon / authenticated: permission denied, so no /rest/v1/rpc bypass).
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261207110000_paskulitan_registrations.sql
\ir ../../backend/supabase/migrations/20261207110000_paskulitan_registrations.sql
select pg_temp.expect('TC-7 six settings', 6::bigint,
  (select count(*) from public.admin_settings where key in ('paskulitan_signup_cap', 'paskulitan_open_from',
   'paskulitan_open_until', 'paskulitan_voucher_vnd', 'paskulitan_voucher_count', 'paskulitan_min_order_vnd')));

create temp table g18 as select i, pg_temp.t_user('g18 ' || i) as uid from generate_series(1, 10) i;

-- TC-7: cap 3, ten calls -> 3 'ok', 7 'full' (one transaction here; the advisory lock serialises real parallel calls)
create temp table g18_res as
  select i, public.register_campaign('TEST g18', uid, 'g18-' || i || '@example.invalid', 3, 'TEST consent', 'en-PH') as r
  from g18 order by i;
select pg_temp.expect('TC-7 3 ok', 3::bigint, (select count(*) from g18_res where r = 'ok'));
select pg_temp.expect('TC-7 7 full', 7::bigint, (select count(*) from g18_res where r = 'full'));
select pg_temp.expect('TC-7 3 rows', 3::bigint, (select count(*) from public.campaign_registrations where campaign = 'TEST g18'));
select pg_temp.expect('TC-7 consent_at set by the DB', 3::bigint,
  (select count(*) from public.campaign_registrations where campaign = 'TEST g18' and consent_at is not null));

-- duplicate wins over full: same account, or same normalised email on another account
select pg_temp.expect('D2 same account', 'duplicate'::text,
  public.register_campaign('TEST g18', (select uid from g18 where i = 1), 'other@example.invalid', 100, 'c', 'en-PH'));
select pg_temp.expect('D2 same email', 'duplicate'::text,
  public.register_campaign('TEST g18', (select uid from g18 where i = 9), 'g18-1@example.invalid', 100, 'c', 'vi'));
select pg_temp.expect('other campaign is separate', 'ok'::text,
  public.register_campaign('TEST g18 b', (select uid from g18 where i = 1), 'g18-1@example.invalid', 1, 'c', 'vi'));
select pg_temp.expect_error('D4 locale', format($q$select public.register_campaign('TEST g18 c', %L, 'x@example.invalid', 5, 'c', 'xx')$q$,
  (select uid from g18 where i = 2)), '%consent_locale_check%');

-- TC-19: anon and authenticated may not run it (42501 permission denied for function, not just RLS on the insert)
set local role anon;
do $$ begin
  perform public.register_campaign('TEST g18 d', gen_random_uuid(), 'anon@example.invalid', 5, 'c', 'en-PH');
  raise exception 'TC-19 anon: no permission error';
exception when insufficient_privilege then
  if sqlerrm not like 'permission denied for function%' then raise; end if;   -- not RLS: the revoke itself
end $$;
reset role;
set local role authenticated;
do $$ begin
  perform public.register_campaign('TEST g18 d', gen_random_uuid(), 'auth@example.invalid', 5, 'c', 'en-PH');
  raise exception 'TC-19 authenticated: no permission error';
exception when insufficient_privilege then
  if sqlerrm not like 'permission denied for function%' then raise; end if;   -- not RLS: the revoke itself
end $$;
reset role;
select uid as svc_uid from g18 where i = 3 \gset
set local role service_role;
select public.register_campaign('TEST g18 e', :'svc_uid', 'svc@example.invalid', 5, 'c', 'en-PH') as svc_r \gset
reset role;
select pg_temp.expect('TC-19 service_role ok', 'ok'::text, :'svc_r');

-- deleting the account deletes its rows (on delete cascade)
delete from auth.users where id = (select uid from g18 where i = 1);
select pg_temp.expect('B5 cascade', 0::bigint,
  (select count(*) from public.campaign_registrations where user_id = (select uid from g18 where i = 1)));

-- no TEST row is left: the test's own transaction rolls back
rollback;
