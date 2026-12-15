begin;
-- G20 Paskulitan vouchers (20261208090000_vouchers.sql, flow 20261207-voucher V7, V8, V25, D4, D5): one live order per
-- voucher, one account per phone, the money CHECKs, activation once, only service_role may activate.
-- Run in one transaction: the second statement is refused by the unique index / primary key (Postgres makes it hold
-- for statements at the same moment too).
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261208090000_vouchers.sql
\ir ../../backend/supabase/migrations/20261208090000_vouchers.sql
-- the switch exists and is 0 or 1; admins flip it on DEV (L117), the migration seeds 0
select pg_temp.expect('switch is 0 or 1', true, (select value in ('0'::jsonb, '1'::jsonb) from public.admin_settings where key = 'paskulitan_voucher_enabled'));

-- a sign-up with a token (the email job stores only the hash)
create temp table g20 as select pg_temp.t_user('g20 buyer') as buyer, pg_temp.t_seller('g20 store') as seller;
insert into public.campaign_registrations (campaign, user_id, email_normalized, consent_text, consent_locale)
  select 'TEST g20', buyer, 'g20@example.invalid', 'TEST consent', 'en-PH' from g20;
update public.campaign_registrations set activation_token_hash = encode(sha256('tok-g20'), 'hex'), activation_email_sent_at = now()
  where campaign = 'TEST g20';

-- V25: activate gives 5 vouchers once; again (2nd tab) adds nothing; an unknown token gives null
select pg_temp.expect('V25 email back', 'g20@example.invalid'::text,
  public.activate_campaign_vouchers(encode(sha256('tok-g20'), 'hex'), 5, 20000));
select pg_temp.expect('V25 twice', 'g20@example.invalid'::text,
  public.activate_campaign_vouchers(encode(sha256('tok-g20'), 'hex'), 5, 20000));
select pg_temp.expect('V25 five vouchers', 5::bigint, (select count(*) from public.vouchers where campaign = 'TEST g20'));
select pg_temp.expect('V25 activated', 1::bigint,
  (select count(*) from public.campaign_registrations where campaign = 'TEST g20' and activated_at is not null));
select pg_temp.expect('V25 unknown token', null::text, public.activate_campaign_vouchers('nope', 5, 20000));

-- an unpaid order holding voucher 1: 100.000 dishes + 25.000 delivery - 20.000
create temp table g20_v as select id from public.vouchers where campaign = 'TEST g20' and seq = 1;
create temp table g20_o as select pg_temp.t_order((select seller from g20), 100000, 'pending', p_paid_at => null, p_delivery_fee => 25000) as id;
update public.orders set voucher_id = (select id from g20_v), discount_amount = 20000, total_amount = 105000
  where id = (select id from g20_o);

-- V7: a second order not cancelled with the same voucher is refused; after a cancel the voucher is free again
select pg_temp.expect_error('V7 second live order', format($q$
  update public.orders set voucher_id = %L, discount_amount = 20000, total_amount = 105000 where id = %L$q$,
  (select id from g20_v), pg_temp.t_order((select seller from g20), 100000, 'pending', p_paid_at => null, p_delivery_fee => 25000)),
  '%orders_voucher_live%');
update public.orders set status = 'cancelled' where id = (select id from g20_o);
create temp table g20_o2 as select pg_temp.t_order((select seller from g20), 100000, 'pending', p_paid_at => null, p_delivery_fee => 25000) as id;
update public.orders set voucher_id = (select id from g20_v), discount_amount = 20000, total_amount = 105000
  where id = (select id from g20_o2);
select pg_temp.expect('V7 reused after cancel', 2::bigint, (select count(*) from public.orders where voucher_id = (select id from g20_v)));

-- D4: the money CHECKs
select pg_temp.expect_error('D4 total = subtotal + fee - discount', format($q$
  update public.orders set total_amount = 125000 where id = %L$q$, (select id from g20_o2)), '%orders_total_amount_check%');
select pg_temp.expect_error('D4 discount <= subtotal', format($q$
  update public.orders set discount_amount = 100001, total_amount = 24999 where id = %L$q$, (select id from g20_o2)),
  '%orders_discount_amount_check%');
select pg_temp.expect_error('D4 discount >= 0', format($q$
  update public.orders set discount_amount = -1, total_amount = 125001 where id = %L$q$, (select id from g20_o2)),
  '%orders_discount_amount_check%');

-- V8: one account per phone; a second account's claim does not take it
insert into public.voucher_claims (campaign, kind, value, user_id) select 'TEST g20', 'phone', '+84902222222', buyer from g20;
insert into public.voucher_claims (campaign, kind, value, user_id) values ('TEST g20', 'phone', '+84902222222', gen_random_uuid())
  on conflict do nothing;
select pg_temp.expect('V8 first account keeps the phone', (select buyer from g20),
  (select user_id from public.voucher_claims where campaign = 'TEST g20' and value = '+84902222222'));
select pg_temp.expect_error('V8 only phone', $q$insert into public.voucher_claims (campaign, kind, value, user_id)
  values ('TEST g20', 'address', 'x', gen_random_uuid())$q$, '%voucher_claims_kind_check%');

-- BM2: only service_role may run the new function (no /rest/v1/rpc bypass)
select pg_temp.expect('BM2 anon', false, has_function_privilege('anon', 'public.activate_campaign_vouchers(text, integer, integer)', 'execute'));
select pg_temp.expect('BM2 authenticated', false, has_function_privilege('authenticated', 'public.activate_campaign_vouchers(text, integer, integer)', 'execute'));
select pg_temp.expect('BM2 service_role', true, has_function_privilege('service_role', 'public.activate_campaign_vouchers(text, integer, integer)', 'execute'));

-- D5 / QA spec #4: deleting the buyer deletes its vouchers, the order keeps its discount (voucher_id null), the phone stays taken
create temp table g20_o3 as select id from g20_o2;
delete from auth.users where id = (select buyer from g20);
select pg_temp.expect('D5 vouchers gone', 0::bigint, (select count(*) from public.vouchers where campaign = 'TEST g20'));
select pg_temp.expect('D5 order keeps the discount', 20000::numeric,
  (select discount_amount from public.orders where id = (select id from g20_o3) and voucher_id is null));
select pg_temp.expect('QA spec #4 phone still taken', 1::bigint,
  (select count(*) from public.voucher_claims where campaign = 'TEST g20'));

rollback;
