begin;
-- G21 vouchers at sign-up (20261210090000_paskulitan_vouchers_at_signup.sql, flow 20261207-voucher wave 2e TC-E1, E3, E4):
-- register_campaign 'ok' for 'paskulitan' gives paskulitan_voucher_count vouchers of paskulitan_voucher_vnd in the same
-- transaction; 'full' / 'duplicate' / another campaign give none; bad or missing settings fall back to 5 / 20000;
-- the migration tops up sign-ups not activated yet and leaves activated ones alone; only service_role may call it.
\ir _fixtures.sql

-- the top-up's cases, made before the migration runs: one sign-up not activated, one activated with its 2 vouchers
create temp table g21 as select i, pg_temp.t_user('g21 ' || i) as uid from generate_series(1, 7) i;
insert into public.campaign_registrations (campaign, user_id, email_normalized, consent_text, consent_locale, activated_at)
  select 'paskulitan', uid, 'g21-' || i || '@example.invalid', 'TEST consent', 'en-PH',
         case when i = 2 then '2026-12-08 10:00+07'::timestamptz end
  from g21 where i in (1, 2);
insert into public.vouchers (campaign, user_id, seq, value_vnd)
  select 'paskulitan', uid, s, 20000 from g21 cross join generate_series(1, 2) s where i = 2;
update public.admin_settings set value = '5' where key = 'paskulitan_voucher_count';
update public.admin_settings set value = '"20000"' where key = 'paskulitan_voucher_vnd';   -- QA #2: a jsonb string

\ir ../../backend/supabase/migrations/20261210090000_paskulitan_vouchers_at_signup.sql
\ir ../../backend/supabase/migrations/20261210090000_paskulitan_vouchers_at_signup.sql

-- TC-E4: not activated -> 5 vouchers of 20.000 + activated_at; activated -> still its 2 vouchers, same activated_at
select pg_temp.expect('TC-E4 topped up', 5::bigint, (select count(*) from public.vouchers v join g21 on v.user_id = uid
  where i = 1 and v.campaign = 'paskulitan' and v.value_vnd = 20000));
select pg_temp.expect('TC-E4 topped up activated', 1::bigint, (select count(*) from public.campaign_registrations r join g21
  on r.user_id = uid where i = 1 and r.activated_at is not null));
select pg_temp.expect('TC-E4 activated one unchanged', 2::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 2));
select pg_temp.expect('TC-E4 activated_at kept', '2026-12-08 10:00+07'::timestamptz,
  (select activated_at from public.campaign_registrations r join g21 on r.user_id = uid where i = 2));
select pg_temp.expect('TC-E4 no paskulitan sign-up left without vouchers', 0::bigint,
  (select count(*) from public.campaign_registrations where campaign = 'paskulitan' and activated_at is null));

-- TC-E1 / E3: the last place. Cap = sign-ups now + 1: the first call gets it with its vouchers, the next is 'full' with none.
-- (Two calls at the same moment are serialised by the function's advisory lock, as in g18; one transaction runs them in turn.)
update public.admin_settings set value = '3' where key = 'paskulitan_voucher_count';
select (select count(*) from public.campaign_registrations where campaign = 'paskulitan') + 1 as cap \gset
select pg_temp.expect('TC-E3 last place ok', 'ok'::text,
  public.register_campaign('paskulitan', (select uid from g21 where i = 3), 'g21-3@example.invalid', :cap, 'c', 'en-PH'));
select pg_temp.expect('TC-E3 then full', 'full'::text,
  public.register_campaign('paskulitan', (select uid from g21 where i = 4), 'g21-4@example.invalid', :cap, 'c', 'vi'));
select pg_temp.expect('TC-E1 count and value from settings (value a jsonb string)', 3::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 3 and v.value_vnd = 20000));
select pg_temp.expect('TC-E1 activated at sign-up', 1::bigint, (select count(*) from public.campaign_registrations r join g21
  on r.user_id = uid where i = 3 and r.activated_at is not null));
select pg_temp.expect('TC-E3 full gets none', 0::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 4));

-- TC-E3: the same account again -> duplicate, still 3 vouchers
select pg_temp.expect('TC-E3 duplicate', 'duplicate'::text,
  public.register_campaign('paskulitan', (select uid from g21 where i = 3), 'other@example.invalid', 1000, 'c', 'en-PH'));
select pg_temp.expect('TC-E3 no doubling', 3::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 3));

-- QA #2: settings missing / zero / not a number -> 5 x 20.000
delete from public.admin_settings where key = 'paskulitan_voucher_vnd';
update public.admin_settings set value = '"abc"' where key = 'paskulitan_voucher_count';
select public.register_campaign('paskulitan', (select uid from g21 where i = 5), 'g21-5@example.invalid', 1000, 'c', 'en-PH');
select pg_temp.expect('QA2 missing vnd, bad count -> 5 x 20.000', 5::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 5 and v.value_vnd = 20000));

-- QA #7: another campaign gets no voucher
select public.register_campaign('TEST g21', (select uid from g21 where i = 6), 'g21-6@example.invalid', 1000, 'c', 'en-PH');
select pg_temp.expect('QA7 other campaign: no vouchers', 0::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 6));

-- TC-E3: only service_role may run it (the grants, not RLS)
select pg_temp.expect('TC-E3 anon', false,
  has_function_privilege('anon', 'public.register_campaign(text, uuid, text, integer, text, text)', 'execute'));
select pg_temp.expect('TC-E3 authenticated', false,
  has_function_privilege('authenticated', 'public.register_campaign(text, uuid, text, integer, text, text)', 'execute'));
select pg_temp.expect('TC-E3 service_role', true,
  has_function_privilege('service_role', 'public.register_campaign(text, uuid, text, integer, text, text)', 'execute'));
-- the backend's own role (service_role, as PostgREST runs the RPC) writes the vouchers too
select uid as g21_svc from g21 where i = 7 \gset
set local role service_role;
select public.register_campaign('paskulitan', :'g21_svc', 'g21-7@example.invalid', 1000, 'c', 'en-PH') as svc_r \gset
reset role;
select pg_temp.expect('TC-E1 service_role ok', 'ok'::text, :'svc_r');
select pg_temp.expect('TC-E1 service_role gets the vouchers', 5::bigint,
  (select count(*) from public.vouchers v join g21 on v.user_id = uid where i = 7));
select pg_temp.expect('one register_campaign only', 1::bigint, (select count(*) from pg_proc where proname = 'register_campaign'));

-- no TEST row is left: the test's own transaction rolls back
rollback;
