begin;
-- G22 admin take-back of Paskulitan vouchers (20261210180000_admin_paskulitan_remove.sql, flow 20261207-voucher wave 2f
-- TC-F1..F7, F10): unused vouchers and vouchers of cancelled orders go, vouchers of orders not cancelled stay; the sign-up
-- goes only when asked; one history row per call; an unknown id writes nothing; only service_role may call it.
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261210180000_admin_paskulitan_remove.sql
\ir ../../backend/supabase/migrations/20261210180000_admin_paskulitan_remove.sql

update public.admin_settings set value = '5' where key = 'paskulitan_voucher_count';
update public.admin_settings set value = '20000' where key = 'paskulitan_voucher_vnd';
create temp table g22 as select i, pg_temp.t_user('g22 ' || i) as uid from generate_series(1, 4) i;
select public.register_campaign('paskulitan', uid, 'g22-' || i || '@example.invalid', 1000000, 'TEST consent', 'en-PH') from g22;
create temp table g22r as select g.i, g.uid, r.id as reg from g22 g join public.campaign_registrations r on r.user_id = g.uid;
create function pg_temp.reg(p_i int) returns bigint language sql as $$ select reg from g22r where i = p_i $$;
create function pg_temp.uid(p_i int) returns uuid language sql as $$ select uid from g22r where i = p_i $$;
create function pg_temp.n_vouchers(p_i int) returns bigint language sql as $$
  select count(*) from public.vouchers where campaign = 'paskulitan' and user_id = pg_temp.uid(p_i) $$;
create function pg_temp.n_history(p_i int) returns bigint language sql as $$
  select count(*) from public.history_admin_actions where params ->> 'registration_id' = pg_temp.reg(p_i)::text $$;
-- one call on guest p_i; the user_id it returns must be that guest's, the rest is compared by the caller
create function pg_temp.rm(p_i int, p_delete boolean, p_reason text) returns jsonb language plpgsql as $$
declare j jsonb := public.admin_paskulitan_remove(pg_temp.reg(p_i), p_delete, 'TEST admin', p_reason);
begin
  perform pg_temp.expect('user_id returned', pg_temp.uid(p_i)::text, j ->> 'user_id');
  return j - 'user_id';
end $$;
select pg_temp.expect('setup 4 x 5 vouchers', 20::bigint,
  (select count(*) from public.vouchers v join g22 on v.user_id = uid));

-- TC-F1: 5 unused -> 5 deleted, 0 kept; the sign-up stays; 1 history row 'revoke' with the reason and actor
select pg_temp.expect('TC-F1 result', '{"vouchers_deleted": 5, "vouchers_kept": 0, "registration_deleted": false}'::jsonb,
  pg_temp.rm(1, false, 'TEST fake sign-up'));
select pg_temp.expect('TC-F1 no voucher left', 0::bigint, pg_temp.n_vouchers(1));
select pg_temp.expect('TC-F1 sign-up kept', 1::bigint, (select count(*) from public.campaign_registrations where id = pg_temp.reg(1)));
select pg_temp.expect('TC-F1 history', 1::bigint, (select count(*) from public.history_admin_actions
  where params ->> 'registration_id' = pg_temp.reg(1)::text and action = 'paskulitan_revoke_vouchers' and actor = 'TEST admin'
    and params ->> 'reason' = 'TEST fake sign-up' and params ->> 'email' = 'g22-1@example.invalid'
    and result = '{"vouchers_deleted": 5, "vouchers_kept": 0}'::jsonb));

-- TC-F5: after a take-back the guest signs up again -> duplicate, no new voucher
select pg_temp.expect('TC-F5 duplicate', 'duplicate'::text,
  public.register_campaign('paskulitan', pg_temp.uid(1), 'g22-1@example.invalid', 1000000, 'c', 'en-PH'));
select pg_temp.expect('TC-F5 still 0', 0::bigint, pg_temp.n_vouchers(1));

-- TC-F2: guest 2 has vouchers 1..4 in orders pending / confirmed (paid) / done / cancelled, voucher 5 unused
create temp table g22o as
  select seq, s.status, pg_temp.t_order(pg_temp.t_seller('g22 store ' || seq), 100000, s.status,
                                        p_paid_at => case when s.status = 'pending' then null else '2026-12-14 10:00+07'::timestamptz end,
                                        p_delivery_fee => 25000) as id
  from (values (1, 'pending'), (2, 'confirmed'), (3, 'done'), (4, 'cancelled')) s(seq, status);
update public.orders o set voucher_id = v.id, discount_amount = 20000, total_amount = 105000
  from g22o, public.vouchers v
 where o.id = g22o.id and v.campaign = 'paskulitan' and v.user_id = pg_temp.uid(2) and v.seq = g22o.seq;
create temp table g22_used as select count(*) as n from public.orders where discount_amount > 0;   -- the admin card's vouchers_used
select pg_temp.expect('TC-F2 result', '{"vouchers_deleted": 2, "vouchers_kept": 3, "registration_deleted": false}'::jsonb,
  pg_temp.rm(2, false, 'TEST'));
select pg_temp.expect('TC-F2 kept = pending, paid, done', '1,2,3'::text, (select string_agg(seq::text, ',' order by seq)
  from public.vouchers where campaign = 'paskulitan' and user_id = pg_temp.uid(2)));
select pg_temp.expect('TC-F2 cancelled order keeps its discount, voucher_id null', 1::bigint, (select count(*) from public.orders
  where id = (select id from g22o where seq = 4) and voucher_id is null and discount_amount = 20000 and total_amount = 105000));
select pg_temp.expect('TC-F2 vouchers_used unchanged', (select n from g22_used),
  (select count(*) from public.orders where discount_amount > 0));

-- TC-F10: again on the same guest -> 0 deleted, the 3 kept, one more history row
select pg_temp.expect('TC-F10 result', '{"vouchers_deleted": 0, "vouchers_kept": 3, "registration_deleted": false}'::jsonb,
  pg_temp.rm(2, false, 'TEST again'));
select pg_temp.expect('TC-F10 two history rows', 2::bigint, pg_temp.n_history(2));

-- TC-F4: delete the sign-up, the same account signs up again -> ok, total = count (the kept vouchers hold seq 1..3)
select pg_temp.expect('TC-F4 result', '{"vouchers_deleted": 0, "vouchers_kept": 3, "registration_deleted": true}'::jsonb,
  pg_temp.rm(2, true, 'TEST delete'));
select pg_temp.expect('TC-F4 sign-up again', 'ok'::text,
  public.register_campaign('paskulitan', pg_temp.uid(2), 'g22-2@example.invalid', 1000000, 'c', 'en-PH'));
select pg_temp.expect('TC-F4 total = count', 5::bigint, pg_temp.n_vouchers(2));

-- TC-F3: delete the sign-up of guest 3 -> row gone, 5 deleted, history 'delete' with the consent; signs up again -> ok + 5
select pg_temp.expect('TC-F3 result', '{"vouchers_deleted": 5, "vouchers_kept": 0, "registration_deleted": true}'::jsonb,
  pg_temp.rm(3, true, 'TEST delete'));
select pg_temp.expect('TC-F3 sign-up gone', 0::bigint, (select count(*) from public.campaign_registrations where id = pg_temp.reg(3)));
select pg_temp.expect('TC-F3 history keeps the consent', 1::bigint, (select count(*) from public.history_admin_actions
  where params ->> 'registration_id' = pg_temp.reg(3)::text and action = 'paskulitan_delete_registration'
    and params ->> 'consent_locale' = 'en-PH' and params ->> 'consent_at' is not null));
select pg_temp.expect('TC-F3 sign-up again', 'ok'::text,
  public.register_campaign('paskulitan', pg_temp.uid(3), 'g22-3@example.invalid', 1000000, 'c', 'vi'));
select pg_temp.expect('TC-F3 5 vouchers again', 5::bigint, pg_temp.n_vouchers(3));

-- TC-F6: an unknown id, or a sign-up of another campaign -> not_found, nothing deleted, no history
insert into public.campaign_registrations (campaign, user_id, email_normalized, consent_text, consent_locale)
  values ('TEST g22', pg_temp.uid(4), 'g22-4@example.invalid', 'c', 'en-PH');
create temp table g22_h as select count(*) as n from public.history_admin_actions;
select pg_temp.expect('TC-F6 unknown id', '{"reason": "not_found"}'::jsonb,
  public.admin_paskulitan_remove(-1, true, 'TEST admin', 'TEST'));
select pg_temp.expect('TC-F6 other campaign', '{"reason": "not_found"}'::jsonb,
  public.admin_paskulitan_remove((select id from public.campaign_registrations where campaign = 'TEST g22'), true, 'TEST admin', 'TEST'));
select pg_temp.expect('TC-F6 other campaign row kept', 1::bigint, (select count(*) from public.campaign_registrations where campaign = 'TEST g22'));
select pg_temp.expect('TC-F6 no history', (select n from g22_h), (select count(*) from public.history_admin_actions));
select pg_temp.expect('TC-F6 guest 4 vouchers kept', 5::bigint, pg_temp.n_vouchers(4));

-- TC-F7: anon and authenticated may not run it (the grants, not RLS); service_role does
set local role anon;
do $$ begin
  perform public.admin_paskulitan_remove(-1, true, 'x', 'x');
  raise exception 'TC-F7 anon: no permission error';
exception when insufficient_privilege then
  if sqlerrm not like 'permission denied for function%' then raise; end if;
end $$;
reset role;
set local role authenticated;
do $$ begin
  perform public.admin_paskulitan_remove(-1, true, 'x', 'x');
  raise exception 'TC-F7 authenticated: no permission error';
exception when insufficient_privilege then
  if sqlerrm not like 'permission denied for function%' then raise; end if;
end $$;
reset role;
select pg_temp.reg(4) as g22_reg4 \gset
set local role service_role;
select public.admin_paskulitan_remove(:'g22_reg4', false, 'TEST admin', 'TEST svc') as svc_r \gset
reset role;
select pg_temp.expect('TC-F7 service_role', '{"vouchers_deleted": 5, "vouchers_kept": 0, "registration_deleted": false}'::jsonb, :'svc_r'::jsonb - 'user_id');

-- no TEST row is left: the test's own transaction rolls back
rollback;
