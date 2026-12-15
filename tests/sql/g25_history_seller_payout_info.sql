begin;
-- G25 payout info history (20261215200000_history_seller_payout_info.sql, flow 20261215-seller-kyc-edit wave 1a):
-- one row per real change of the 4 payout columns, none for other columns or same values, the source label, cascade
-- with the store, no access for app users, and the look-back setting is there.
\ir _fixtures.sql

-- TC-1a.8: the migration runs twice without error
\ir ../../backend/supabase/migrations/20261215200000_history_seller_payout_info.sql
\ir ../../backend/supabase/migrations/20261215200000_history_seller_payout_info.sql

create temp table g25 (sid uuid);
with s as (
  insert into public.seller_profiles (user_id, store_name, slug, bank_name, bank_account_number, bank_account_holder,
                                      tax_resident)
  values (pg_temp.t_user('g25 bank'), 'TEST sql g25 bank', 'test-sql-' || gen_random_uuid(),
          'TEST Bank', '0001112223', 'NGUYEN VAN TEST', true)
  returning id)
insert into g25 select id from s;
create temp view g25_h as
  select h.* from public.history_seller_payout_info h where h.seller_id = (select sid from g25);

-- TC-1a.1: insert with bank -> 1 row, old null, new = the 4 values, source 'direct'
select pg_temp.expect('TC-1a.1 rows', 1::bigint, (select count(*) from g25_h));
select pg_temp.expect('TC-1a.1 row', true, (select old is null and source = 'direct'
  and new = '{"bank_name": "TEST Bank", "bank_account_number": "0001112223",
              "bank_account_holder": "NGUYEN VAN TEST", "tax_resident": true}'::jsonb from g25_h));

-- TC-1a.2: account number changed -> 1 more row with old / new
update public.seller_profiles set bank_account_number = '9998887776' where id = (select sid from g25);
select pg_temp.expect('TC-1a.2 rows', 2::bigint, (select count(*) from g25_h));
select pg_temp.expect('TC-1a.2 row', true, (select old ->> 'bank_account_number' = '0001112223'
  and new ->> 'bank_account_number' = '9998887776' and new ->> 'bank_name' = 'TEST Bank'
  from g25_h order by id desc limit 1));

-- TC-1a.3: other columns -> no row
update public.seller_profiles set store_name = 'TEST sql g25 renamed', phone = '0900000000' where id = (select sid from g25);
-- TC-1a.4: a payout column set to its own value -> no row
update public.seller_profiles set bank_name = 'TEST Bank' where id = (select sid from g25);
select pg_temp.expect('TC-1a.3 / 1a.4 no new rows', 2::bigint, (select count(*) from g25_h));

-- TC-1a.5: a writer that labels its transaction -> that label
select set_config('sariko.change_source', 'request', true);
update public.seller_profiles set bank_account_holder = 'TRAN THI TEST' where id = (select sid from g25);
select pg_temp.expect('TC-1a.5 source', 'request'::text, (select source from g25_h order by id desc limit 1));
select set_config('sariko.change_source', '', true);  -- empty -> 'direct' again
update public.seller_profiles set tax_resident = false where id = (select sid from g25);
select pg_temp.expect('TC-1a.5 empty label = direct', 'direct'::text, (select source from g25_h order by id desc limit 1));

-- TC-1a.13: a store inserted without any of the 4 -> no row
create temp table g25_empty as select pg_temp.t_seller('g25 empty', p_resident => null) as sid;
select pg_temp.expect('TC-1a.13 no row', 0::bigint,
  (select count(*) from public.history_seller_payout_info where seller_id = (select sid from g25_empty)));

-- TC-1a.7 / 1a.12: app users have no privilege at all on the table (BM-1a1), nor on the trigger function
select pg_temp.expect('TC-1a.7 anon select', false,
  has_table_privilege('anon', 'public.history_seller_payout_info', 'select'));
select pg_temp.expect('TC-1a.7 authenticated select', false,
  has_table_privilege('authenticated', 'public.history_seller_payout_info', 'select'));
select pg_temp.expect('trigger function not callable', false,
  has_function_privilege('authenticated', 'public.log_seller_payout_info()', 'execute'));
-- the insert is built before the role switch: the temp tables are not readable by authenticated
select format($$insert into public.history_seller_payout_info (seller_id, new, source) values (%L, '{}', 'TEST')$$, sid)
  as g25_insert from g25 \gset
grant execute on function pg_temp.expect_error(text, text, text) to authenticated;  -- rolled back with the test
set local role authenticated;
select pg_temp.expect_error('TC-1a.7 authenticated select', $$select count(*) from public.history_seller_payout_info$$,
  '%permission denied for table history_seller_payout_info%');
select pg_temp.expect_error('TC-1a.12 authenticated insert', :'g25_insert',
  '%permission denied for table history_seller_payout_info%');
reset role;
select pg_temp.expect('TC-1a.12 no row written', 0::bigint, (select count(*) from g25_h where source = 'TEST'));

-- TC-1a.8: the key exists once, a whole number > 0 (admins change it on DEV, L117: never pin 7 here)
select pg_temp.expect('TC-1a.8 setting', 1::bigint, (select count(*) from public.admin_settings
  where key = 'payout_info_change_days'
    and jsonb_typeof(value) = 'number' and (value #>> '{}')::numeric > 0 and (value #>> '{}')::numeric % 1 = 0));

-- TC-1a.6: delete the store -> no FK error, its history is gone
delete from public.seller_profiles where id = (select sid from g25);
select pg_temp.expect('TC-1a.6 history gone', 0::bigint, (select count(*) from g25_h));

rollback;
