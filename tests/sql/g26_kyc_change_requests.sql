begin;
-- G26 seller change requests (20261216100000_admin_kyc_change_requests.sql, flow 20261215-seller-kyc-edit wave 1b):
-- table checks, one pending per store, and admin_apply_kyc_change_request: all or nothing, the reasons it refuses,
-- both copies of the bank details, the application status untouched, photos, history labels, privileges, cascade.
\ir _fixtures.sql

-- TC-1b.38: the migration runs twice without error
\ir ../../backend/supabase/migrations/20261216100000_admin_kyc_change_requests.sql
\ir ../../backend/supabase/migrations/20261216100000_admin_kyc_change_requests.sql

-- A store with a full bank and an application (the columns the table keeps NOT NULL), status as given.
create function pg_temp.g26_store(p_name text, p_status text default 'approved', p_id_type text default 'cccd')
returns uuid language plpgsql as $$
declare v_sid uuid := pg_temp.t_seller('g26 ' || p_name);
begin
  update public.seller_profiles set bank_name = 'TEST Bank', bank_account_number = '0001112223',
    bank_account_holder = 'NGUYEN VAN TEST' where id = v_sid;
  insert into public.onboarding_applications (source, seller_profile_id, status, submitted_at, full_name, date_of_birth,
    nationality, id_type, id_number, id_expiry_date, email, residential_address, store_name, menu, tier, tax_resident,
    bank_name, bank_account_number, bank_account_holder)
  values ('existing_seller', v_sid, p_status, '2026-12-01 10:00+07', 'Nguyễn Văn Test', '1990-01-01', 'Việt Nam',
    p_id_type, case when p_id_type = 'cccd' then '079090001234' else 'P1234567' end, '2035-01-01',
    'test-sql@example.invalid', '2 Hai Ba Trung', 'TEST sql g26 ' || p_name, '[]', 'community', true,
    'TEST Bank', '0001112223', 'NGUYEN VAN TEST');
  return v_sid;
end $$;

create function pg_temp.g26_app(p_sid uuid) returns uuid language sql as $$
  select id from public.onboarding_applications where seller_profile_id = p_sid
$$;

-- A pending request; old_values = the stored values of the changed fields, as the backend builds them.
create function pg_temp.g26_request(p_sid uuid, p_changes jsonb, p_files jsonb default '[]') returns uuid
language sql as $$
  insert into public.admin_kyc_change_requests (seller_id, changes, old_values, files)
  select p_sid, p_changes,
         (select jsonb_object_agg(k, coalesce(
            case when k in ('bank_name', 'bank_account_number', 'bank_account_holder', 'tax_resident')
                 then (select to_jsonb(s) -> k from public.seller_profiles s where s.id = p_sid)
                 else (select to_jsonb(a) -> k from public.onboarding_applications a where a.seller_profile_id = p_sid)
            end, 'null'::jsonb))
          from jsonb_object_keys(p_changes) k),
         p_files
  returning id
$$;

-- The store's row, application and files in one hash: equal before / after = nothing written.
create function pg_temp.g26_snap(p_sid uuid) returns text language sql as $$
  select md5(concat_ws('|',
    (select s::text from public.seller_profiles s where s.id = p_sid),
    (select string_agg(a::text, ',' order by a.id) from public.onboarding_applications a where a.seller_profile_id = p_sid),
    (select string_agg(f::text, ',' order by f.id) from public.onboarding_files f
       join public.onboarding_applications a on a.id = f.application_id where a.seller_profile_id = p_sid)))
$$;

create function pg_temp.g26_apply(p_request uuid) returns text language sql as $$
  select public.admin_apply_kyc_change_request(p_request, 'test-sql-admin') ->> 'result'
$$;

create function pg_temp.g26_status(p_request uuid) returns text language sql as $$
  select status from public.admin_kyc_change_requests where id = p_request
$$;

-- removed_paths in a fixed order (delete ... returning has none)
create function pg_temp.g26_sorted(p jsonb) returns jsonb language sql as $$
  select coalesce(jsonb_agg(x order by x), '[]') from jsonb_array_elements_text(p) x
$$;

create temp table g26 (k text primary key, sid uuid, rid uuid, snap text);

-- TC-1b.4: a key outside the 13 fields, an empty object, a blank reject reason -> CHECK
insert into g26 (k, sid) values ('main', pg_temp.g26_store('main'));
select format($$insert into public.admin_kyc_change_requests (seller_id, changes, old_values) values (%L, %L, '{}')$$,
              sid, '{"tier": "enterprise", "bank_name": "X"}') as g26_tier,
       format($$insert into public.admin_kyc_change_requests (seller_id, changes, old_values) values (%L, '{}', '{}')$$,
              sid) as g26_empty
from g26 where k = 'main' \gset
select pg_temp.expect_error('TC-1b.4 key tier', :'g26_tier', '%admin_kyc_change_requests_changes_check%');
select pg_temp.expect_error('TC-1b.4 empty changes', :'g26_empty', '%admin_kyc_change_requests_changes_check%');

-- TC-1b.1 / TC-1b.10: a pending request changes nothing; a second pending request of the store -> 23505
update g26 set snap = pg_temp.g26_snap(sid) where k = 'main';
update g26 set rid = pg_temp.g26_request(sid, '{"bank_account_number": "9998887776"}') where k = 'main';
select pg_temp.expect('TC-1b.1 nothing written', snap, pg_temp.g26_snap(sid)) from g26 where k = 'main';
select format($$select pg_temp.g26_request(%L, '{"bank_name": "Other"}')$$, sid) as g26_second from g26 where k = 'main' \gset
select pg_temp.expect_error('TC-1b.10 second pending', :'g26_second', '%admin_kyc_change_requests_one_pending_uidx%');

-- TC-1b.23: rejected with a blank reason -> CHECK
select format($$update public.admin_kyc_change_requests set status = 'rejected', reason = '  ' where id = %L$$, rid)
  as g26_blank from g26 where k = 'main' \gset
select pg_temp.expect_error('TC-1b.23 blank reason', :'g26_blank', '%admin_kyc_change_requests_reason_check%');

-- TC-1b.15: the account changed directly after sending -> stale, nothing written, still pending
update public.seller_profiles set bank_account_number = '5554443332' where id = (select sid from g26 where k = 'main');
update g26 set snap = pg_temp.g26_snap(sid) where k = 'main';
select pg_temp.expect('TC-1b.15 stale', 'stale', pg_temp.g26_apply(rid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.15 nothing written', snap, pg_temp.g26_snap(sid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.15 still pending', 'pending', pg_temp.g26_status(rid)) from g26 where k = 'main';
update public.admin_kyc_change_requests set status = 'cancelled' where id = (select rid from g26 where k = 'main');

-- TC-1b.18 / TC-1b.25 / TC-1b.14: bank + tax residency -> both copies; history labelled with the request,
-- then a direct update in the same transaction is 'direct'; a second call -> not_pending, still one history row
update g26 set rid = pg_temp.g26_request(sid, '{"bank_name": "TEST Bank 2", "bank_account_number": "1231231234",
  "tax_resident": false}') where k = 'main';
select pg_temp.expect('TC-1b.18 ok', 'ok', pg_temp.g26_apply(rid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.18 seller_profiles', true, (select bank_name = 'TEST Bank 2'
  and bank_account_number = '1231231234' and bank_account_holder = 'NGUYEN VAN TEST' and tax_resident = false
  from public.seller_profiles where id = g26.sid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.18 application copy', true, (select a.bank_name = s.bank_name
  and a.bank_account_number = s.bank_account_number and a.bank_account_holder = s.bank_account_holder
  and a.tax_resident = s.tax_resident
  from public.onboarding_applications a join public.seller_profiles s on s.id = a.seller_profile_id
  where s.id = g26.sid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.14 approved', true, (select status = 'approved' and decided_by = 'test-sql-admin'
  and decided_at is not null from public.admin_kyc_change_requests where id = g26.rid)) from g26 where k = 'main';
select pg_temp.expect('TC-1b.14 second call', 'not_pending', pg_temp.g26_apply(rid)) from g26 where k = 'main';
update public.seller_profiles set bank_account_holder = 'NGUYEN VAN TEST B' where id = (select sid from g26 where k = 'main');
select pg_temp.expect('TC-1b.25 sources', 'kyc_request:' || g26.rid || ',direct',
  (select string_agg(source, ',' order by id) from (select id, source from public.history_seller_payout_info
   where seller_id = g26.sid order by id desc limit 2) last2))
from g26 where k = 'main';
select pg_temp.expect('TC-1b.14 one history row per approve', 1::bigint, (select count(*)
  from public.history_seller_payout_info where seller_id = g26.sid and source = 'kyc_request:' || g26.rid))
from g26 where k = 'main';

-- TC-1b.34: withholding already computed on a paid order stays as it was
insert into g26 (k, sid) values ('tax', pg_temp.g26_store('tax'));
insert into g26 (k, sid) select 'tax-order', pg_temp.t_order(sid, 100000, p_wh_vat => 1000, p_wh_pit => 500) from g26 where k = 'tax';
update g26 set rid = pg_temp.g26_request(sid, '{"tax_resident": false}') where k = 'tax';
select pg_temp.expect('TC-1b.34 ok', 'ok', pg_temp.g26_apply(rid)) from g26 where k = 'tax';
select pg_temp.expect('TC-1b.34 order withholding unchanged', true, (select wh_vat_amount = 1000 and wh_pit_amount = 500
  from public.orders where id = (select sid from g26 where k = 'tax-order'))) ;
select pg_temp.expect('TC-1b.34 resident', false, (select tax_resident from public.seller_profiles where id = g26.sid))
from g26 where k = 'tax';

-- TC-1b.16: a payout being transferred blocks a bank change; pending / completed / cancelled / failed do not
do $$
declare v_status text; v_sid uuid; v_rid uuid; v_snap text; v_n int := 0;
begin
  foreach v_status in array array['processing', 'pending', 'completed', 'cancelled', 'failed'] loop
    v_n := v_n + 1;
    v_sid := pg_temp.g26_store('payout ' || v_status);
    insert into public.admin_payouts (seller_id, period_start, period_end, status)
    values (v_sid, date '2026-11-01' + v_n * 7, date '2026-11-07' + v_n * 7, v_status);
    v_rid := pg_temp.g26_request(v_sid, '{"bank_account_number": "4445556667"}');
    v_snap := pg_temp.g26_snap(v_sid);
    if v_status = 'processing' then
      perform pg_temp.expect('TC-1b.16 processing', 'payout_processing', pg_temp.g26_apply(v_rid));
      perform pg_temp.expect('TC-1b.16 processing nothing written', v_snap, pg_temp.g26_snap(v_sid));
      perform pg_temp.expect('TC-1b.16 processing still pending', 'pending', pg_temp.g26_status(v_rid));
    else
      perform pg_temp.expect('TC-1b.16 ' || v_status, 'ok', pg_temp.g26_apply(v_rid));
    end if;
  end loop;
end $$;

-- TC-1b.17: an application CHECK fails half-way -> nothing written, still pending
insert into g26 (k, sid) values ('check', pg_temp.g26_store('check'));
update g26 set rid = pg_temp.g26_request(sid, '{"id_type": "xx", "bank_account_number": "7778889990"}'),
               snap = pg_temp.g26_snap(sid) where k = 'check';
select format($$select pg_temp.g26_apply(%L)$$, rid) as g26_check from g26 where k = 'check' \gset
select pg_temp.expect_error('TC-1b.17 CHECK', :'g26_check', '%onboarding_applications_id_type_check%');
select pg_temp.expect('TC-1b.17 nothing written', snap, pg_temp.g26_snap(sid)) from g26 where k = 'check';
select pg_temp.expect('TC-1b.17 still pending', 'pending', pg_temp.g26_status(rid)) from g26 where k = 'check';

-- TC-1b.19: a name change keeps the application status and submitted_at, whatever the status
do $$
declare v_status text; v_sid uuid; v_before text;
begin
  foreach v_status in array array['submitted', 'needs_info', 'rejected', 'approved'] loop
    v_sid := pg_temp.g26_store('status ' || v_status, v_status);
    v_before := (select status || submitted_at::text from public.onboarding_applications where seller_profile_id = v_sid);
    perform pg_temp.expect('TC-1b.19 ' || v_status, 'ok',
      pg_temp.g26_apply(pg_temp.g26_request(v_sid, '{"full_name": "Nguyễn Văn Test Mới"}')));
    perform pg_temp.expect('TC-1b.19 ' || v_status || ' kept', v_before,
      (select status || submitted_at::text from public.onboarding_applications where seller_profile_id = v_sid));
    perform pg_temp.expect('TC-1b.19 ' || v_status || ' name', 'Nguyễn Văn Test Mới',
      (select full_name from public.onboarding_applications where seller_profile_id = v_sid));
  end loop;
end $$;

-- TC-1b.20: no application, bank change -> seller_profiles only, no application created
insert into g26 (k, sid) values ('noapp', pg_temp.t_seller('g26 noapp'));
update public.seller_profiles set bank_name = 'TEST Bank', bank_account_number = '0001112223',
  bank_account_holder = 'NGUYEN VAN TEST' where id = (select sid from g26 where k = 'noapp');
update g26 set rid = pg_temp.g26_request(sid, '{"bank_account_number": "3332221110"}') where k = 'noapp';
select pg_temp.expect('TC-1b.20 ok', 'ok', pg_temp.g26_apply(rid)) from g26 where k = 'noapp';
select pg_temp.expect('TC-1b.20 written', '3332221110', (select bank_account_number from public.seller_profiles
  where id = g26.sid)) from g26 where k = 'noapp';
select pg_temp.expect('TC-1b.20 no application', 0::bigint, (select count(*) from public.onboarding_applications
  where seller_profile_id = g26.sid)) from g26 where k = 'noapp';

-- TC-1b.7: a passport change without a photo -> photo_missing, nothing written
insert into g26 (k, sid) values ('pass', pg_temp.g26_store('pass', 'approved', 'passport'));
insert into public.onboarding_files (application_id, kind, storage_path, content_type, size_bytes)
select pg_temp.g26_app(sid), 'id_document', 'test-sql/old-' || n || '.jpg', 'image/jpeg', 100
from g26, generate_series(1, 2) n where k = 'pass';
update g26 set rid = pg_temp.g26_request(sid, '{"id_number": "P7654321"}'), snap = pg_temp.g26_snap(sid) where k = 'pass';
select pg_temp.expect('TC-1b.7 photo_missing', 'photo_missing', pg_temp.g26_apply(rid)) from g26 where k = 'pass';
select pg_temp.expect('TC-1b.7 nothing written', snap, pg_temp.g26_snap(sid)) from g26 where k = 'pass';

-- TC-1b.21: the request's 2 photos replace the 2 old ones; removed_paths = the old paths
update public.admin_kyc_change_requests set files = jsonb_build_array(
  jsonb_build_object('storage_path', 'kyc-change/x/new-1.jpg', 'content_type', 'image/jpeg', 'size_bytes', 111),
  jsonb_build_object('storage_path', 'kyc-change/x/new-2.pdf', 'content_type', 'application/pdf', 'size_bytes', 222))
where id = (select rid from g26 where k = 'pass');
select pg_temp.expect('TC-1b.21 removed_paths', '["test-sql/old-1.jpg", "test-sql/old-2.jpg"]'::jsonb,
  (select pg_temp.g26_sorted(public.admin_apply_kyc_change_request(rid, 'test-sql-admin') -> 'removed_paths')
     from g26 where k = 'pass'));
select pg_temp.expect('TC-1b.21 new files', 'kyc-change/x/new-1.jpg:image/jpeg:111,kyc-change/x/new-2.pdf:application/pdf:222',
  (select string_agg(storage_path || ':' || content_type || ':' || size_bytes, ',' order by storage_path)
   from public.onboarding_files where application_id = pg_temp.g26_app(g26.sid) and kind = 'id_document'))
from g26 where k = 'pass';

-- TC-1b.21: passport -> CCCD drops the passport photos
update g26 set rid = pg_temp.g26_request(sid, '{"id_type": "cccd", "id_number": "079090009999"}') where k = 'pass';
select pg_temp.expect('TC-1b.21 cccd removed', '["kyc-change/x/new-1.jpg", "kyc-change/x/new-2.pdf"]'::jsonb,
  (select pg_temp.g26_sorted(public.admin_apply_kyc_change_request(rid, 'test-sql-admin') -> 'removed_paths')
     from g26 where k = 'pass'));
select pg_temp.expect('TC-1b.21 cccd no photo', 0::bigint, (select count(*) from public.onboarding_files
  where application_id = pg_temp.g26_app(g26.sid))) from g26 where k = 'pass';

-- TC-1b.21: a request that needs no photo but has one (data by hand) leaves the application photos alone
insert into g26 (k, sid) values ('nophoto', pg_temp.g26_store('nophoto', 'approved', 'passport'));
insert into public.onboarding_files (application_id, kind, storage_path, content_type, size_bytes)
select pg_temp.g26_app(sid), 'id_document', 'test-sql/keep.jpg', 'image/jpeg', 100 from g26 where k = 'nophoto';
update g26 set rid = pg_temp.g26_request(sid, '{"tax_code": "0123456789"}', jsonb_build_array(jsonb_build_object(
  'storage_path', 'kyc-change/x/extra.jpg', 'content_type', 'image/jpeg', 'size_bytes', 1))) where k = 'nophoto';
select pg_temp.expect('TC-1b.21 no photo needed', '[]'::jsonb,
  (select (public.admin_apply_kyc_change_request(rid, 'test-sql-admin') -> 'removed_paths') from g26 where k = 'nophoto'));
select pg_temp.expect('TC-1b.21 photos kept', 'test-sql/keep.jpg', (select string_agg(storage_path, ',')
  from public.onboarding_files where application_id = pg_temp.g26_app(g26.sid))) from g26 where k = 'nophoto';

-- TC-1b.18 types: dates and a null are cast to the columns; every field not in changes stays as it was
insert into g26 (k, sid) values ('types', pg_temp.g26_store('types'));
update public.onboarding_applications set tax_code = '9998887776' where seller_profile_id = (select sid from g26 where k = 'types');
update g26 set snap = (select (a.full_name, a.nationality, a.id_type, a.id_number, a.residential_address, a.email,
  a.tax_resident, a.bank_name, a.bank_account_number, a.bank_account_holder, a.status, a.submitted_at)::text
  from public.onboarding_applications a where a.seller_profile_id = g26.sid) where k = 'types';
update g26 set rid = pg_temp.g26_request(sid, '{"date_of_birth": "1991-02-03", "id_expiry_date": "2036-04-05",
  "tax_code": null}') where k = 'types';
select pg_temp.expect('TC-1b.18 types ok', 'ok', pg_temp.g26_apply(rid)) from g26 where k = 'types';
select pg_temp.expect('TC-1b.18 types written', true, (select date_of_birth = date '1991-02-03'
  and id_expiry_date = date '2036-04-05' and tax_code is null
  from public.onboarding_applications where seller_profile_id = g26.sid)) from g26 where k = 'types';
select pg_temp.expect('TC-1b.18 types others kept', snap, (select (a.full_name, a.nationality, a.id_type, a.id_number,
  a.residential_address, a.email, a.tax_resident, a.bank_name, a.bank_account_number, a.bank_account_holder, a.status,
  a.submitted_at)::text from public.onboarding_applications a where a.seller_profile_id = g26.sid))
from g26 where k = 'types';
select pg_temp.expect('TC-1b.18 types seller untouched', true, (select bank_name = 'TEST Bank'
  and bank_account_number = '0001112223' and bank_account_holder = 'NGUYEN VAN TEST' and tax_resident
  from public.seller_profiles where id = g26.sid)) from g26 where k = 'types';

-- TC-1b.15 pair (L116): a holder-only request also keeps the name in old_values; the name changed since -> stale
insert into g26 (k, sid) values ('pair', pg_temp.g26_store('pair'));
with i as (insert into public.admin_kyc_change_requests (seller_id, changes, old_values)
  select sid, '{"bank_account_holder": "TEST VAN NGUYEN"}',
         '{"bank_account_holder": "NGUYEN VAN TEST", "full_name": "Nguyễn Văn Test"}' from g26 where k = 'pair'
  returning id)
update g26 set rid = (select id from i) where k = 'pair';
update public.onboarding_applications set full_name = 'Nguyễn Văn Test Khác'
where seller_profile_id = (select sid from g26 where k = 'pair');
update g26 set snap = pg_temp.g26_snap(sid) where k = 'pair';
select pg_temp.expect('TC-1b.15 pair stale', 'stale', pg_temp.g26_apply(rid)) from g26 where k = 'pair';
select pg_temp.expect('TC-1b.15 pair nothing written', snap, pg_temp.g26_snap(sid)) from g26 where k = 'pair';

-- TC-1b.26: app users cannot read / write the table or call the function
select pg_temp.expect('TC-1b.26 anon fn', false,
  has_function_privilege('anon', 'public.admin_apply_kyc_change_request(uuid, text)', 'execute'));
select pg_temp.expect('TC-1b.26 authenticated fn', false,
  has_function_privilege('authenticated', 'public.admin_apply_kyc_change_request(uuid, text)', 'execute'));
select pg_temp.expect('TC-1b.26 anon table', false,
  has_table_privilege('anon', 'public.admin_kyc_change_requests', 'select')
  or has_table_privilege('anon', 'public.admin_kyc_change_requests', 'insert'));
select pg_temp.expect('TC-1b.26 authenticated table', false,
  has_table_privilege('authenticated', 'public.admin_kyc_change_requests', 'select')
  or has_table_privilege('authenticated', 'public.admin_kyc_change_requests', 'insert'));
select format($$select public.admin_apply_kyc_change_request(%L, 'x')$$, rid) as g26_call from g26 where k = 'main' \gset
grant execute on function pg_temp.expect_error(text, text, text) to authenticated;  -- rolled back with the test
set local role authenticated;
select pg_temp.expect_error('TC-1b.26 select', $$select count(*) from public.admin_kyc_change_requests$$,
  '%permission denied for table admin_kyc_change_requests%');
select pg_temp.expect_error('TC-1b.26 call', :'g26_call', '%permission denied for function admin_apply_kyc_change_request%');
reset role;

-- TC-1b.38: the key exists once, a whole number > 0 (admins change it on DEV, L117: never pin 3 here)
select pg_temp.expect('TC-1b.38 setting', 1::bigint, (select count(*) from public.admin_settings
  where key = 'seller_kyc_edit_requests_per_day'
    and jsonb_typeof(value) = 'number' and (value #>> '{}')::numeric > 0 and (value #>> '{}')::numeric % 1 = 0));

-- TC-1b.31: deleting a store with a pending request -> no FK error, its requests are gone
insert into g26 (k, sid) values ('delete', pg_temp.g26_store('delete'));
update g26 set rid = pg_temp.g26_request(sid, '{"bank_name": "Other"}') where k = 'delete';
delete from public.seller_profiles where id = (select sid from g26 where k = 'delete');
select pg_temp.expect('TC-1b.31 requests gone', 0::bigint, (select count(*) from public.admin_kyc_change_requests
  where seller_id = g26.sid)) from g26 where k = 'delete';

rollback;
