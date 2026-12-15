begin;
-- G23 event / promotion push opt-in (20261212200000_promo_push_consent.sql, flow 20261212-admin-announcements wave A):
-- the table's checks hold, and deleting the account (admin "Delete account" = auth delete) takes its consent rows with it
-- (TC-A18); the daily-limit setting is there.
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261212200000_promo_push_consent.sql
\ir ../../backend/supabase/migrations/20261212200000_promo_push_consent.sql

create temp table g23 as select pg_temp.t_user('g23 promo') as uid;
update public.users set promo_push_at = now() where id = (select uid from g23);
insert into public.history_promo_push_consent (user_id, opted_in, locale, consent_text, source)
select uid, v.on_, 'vi', 'TEST consent', v.source from g23,
  (values (true, 'account'), (false, 'seller_settings'), (true, 'invite_order'), (true, 'invite_paskulitan')) v(on_, source);
select pg_temp.expect('4 history rows', 4::bigint,
  (select count(*) from public.history_promo_push_consent where user_id = (select uid from g23)));

-- G4: RLS on, no policy -> a signed-in app user reads none of it (DEV has no ensure_rls trigger to add it)
set local role authenticated;
select count(*) as g23_seen from public.history_promo_push_consent \gset
reset role;
select pg_temp.expect('RLS: authenticated sees 0 rows', 0::bigint, :g23_seen::bigint);

select pg_temp.expect_error('locale check', $$insert into public.history_promo_push_consent (user_id, opted_in, locale, consent_text, source)
  select uid, true, 'fr', 'TEST', 'account' from g23$$, '%history_promo_push_consent_locale_check%');
select pg_temp.expect_error('source check', $$insert into public.history_promo_push_consent (user_id, opted_in, locale, consent_text, source)
  select uid, true, 'vi', 'TEST', 'x' from g23$$, '%history_promo_push_consent_source_check%');

-- the key exists and is > 0; its value is the admin's to change on DEV (L117: never pin 20 here)
select pg_temp.expect('setting', true,
  (select jsonb_typeof(value) = 'number' and (value #>> '{}')::numeric > 0 and (value #>> '{}')::numeric % 1 = 0 from public.admin_settings where key = 'promo_push_changes_per_day'));

-- TC-A18: delete the account -> no FK error, its consent rows are gone
delete from auth.users where id = (select uid from g23);
select pg_temp.expect('TC-A18 user gone', 0::bigint, (select count(*) from public.users where id = (select uid from g23)));
select pg_temp.expect('TC-A18 history gone', 0::bigint,
  (select count(*) from public.history_promo_push_consent where user_id = (select uid from g23)));

rollback;
