begin;
-- G28 seller plan prices (20261221090000_plan_prices_t100.sql, flow 20261221-plan-prices T100): the old PROD prices
-- 720.000 / 1.200.000 / 2.200.000 / founding 720.000 become 750.000 / 1.250.000 / 2.300.000 / 750.000; a price the
-- admin changed by hand is kept; nothing else in admin_tier_config moves; a second run changes nothing.
-- A row the migration rewrote gets a new ctid, so "same ctid" = "0 rows changed".
\ir _fixtures.sql

-- TC-2: prices already new (DEV, pinned here so an admin edit on DEV doesn't matter) -> 0 rows changed, no error
update public.admin_tier_config t set monthly_fee_vnd = v.fee
  from (values ('tindahan', 750000), ('negosyo', 1250000), ('enterprise', 2300000), ('founding', 750000)) v(tier, fee)
 where t.tier = v.tier;
create temp table g28_ctid as select tier, ctid as old_ctid from public.admin_tier_config;
\ir ../../backend/supabase/migrations/20261221090000_plan_prices_t100.sql
select pg_temp.expect('TC-2 0 rows changed', 0::bigint,
  (select count(*) from public.admin_tier_config t join g28_ctid c using (tier) where t.ctid <> c.old_ctid));

-- TC-1 / TC-11: old PROD prices -> 4 prices new, every other column of every row and the free plans unchanged
update public.admin_tier_config t set monthly_fee_vnd = v.fee
  from (values ('tindahan', 720000), ('negosyo', 1200000), ('enterprise', 2200000), ('founding', 720000)) v(tier, fee)
 where t.tier = v.tier;
create temp table g28_before as select * from public.admin_tier_config;
\ir ../../backend/supabase/migrations/20261221090000_plan_prices_t100.sql
select pg_temp.expect('TC-1 new prices', 'enterprise=2300000 founding=750000 negosyo=1250000 tindahan=750000',
  (select string_agg(tier || '=' || monthly_fee_vnd, ' ' order by tier) from public.admin_tier_config
    where tier in ('tindahan', 'negosyo', 'enterprise', 'founding')));
select pg_temp.expect('TC-11 other columns unchanged', 0::bigint,
  (select count(*) from public.admin_tier_config t join g28_before b using (tier)
    where to_jsonb(t) - 'monthly_fee_vnd' <> to_jsonb(b) - 'monthly_fee_vnd'));
select pg_temp.expect('TC-11 only 4 prices changed', 'enterprise,founding,negosyo,tindahan',
  (select string_agg(tier, ',' order by tier) from public.admin_tier_config t join g28_before b using (tier)
    where t.monthly_fee_vnd <> b.monthly_fee_vnd));
select pg_temp.expect('TC-11 row count', 0::bigint,
  (select count(*) from public.admin_tier_config t full join g28_before b using (tier) where t.tier is null or b.tier is null));
-- TC-4: the founding commission rate is the same and the lock trigger let the update through
select pg_temp.expect('TC-4 founding commission', (select commission_rate from g28_before where tier = 'founding'),
  (select commission_rate from public.admin_tier_config where tier = 'founding'));

-- TC-10: a second run on the now-new prices changes 0 rows, the 4 prices stay new
truncate g28_ctid;
insert into g28_ctid select tier, ctid from public.admin_tier_config;
\ir ../../backend/supabase/migrations/20261221090000_plan_prices_t100.sql
select pg_temp.expect('TC-10 second run 0 rows', 0::bigint,
  (select count(*) from public.admin_tier_config t join g28_ctid c using (tier) where t.ctid <> c.old_ctid));
select pg_temp.expect('TC-10 still new', 'enterprise=2300000 founding=750000 negosyo=1250000 tindahan=750000',
  (select string_agg(tier || '=' || monthly_fee_vnd, ' ' order by tier) from public.admin_tier_config
    where tier in ('tindahan', 'negosyo', 'enterprise', 'founding')));

-- TC-9: the monthly fee charged after the migration is the new price (prices NOT set by hand here, unlike g6_fees.sql).
-- Founding months are free from max(fee_start_date, store's month), so the start is 5 months back: a founding
-- store made then pays months 5 and 6 (after 4 free); a tindahan store made today pays this month.
select pg_temp.t_setting('founding_free_months', '4');
select (date_trunc('month', now() at time zone 'Asia/Ho_Chi_Minh') - interval '5 months')::date as m5 \gset
select pg_temp.t_setting('fee_start_date', to_jsonb(to_char(:'m5'::date, 'YYYYMMDD')::int));
select pg_temp.t_seller('g28 tindahan', p_tier => 'tindahan', p_created_at => (now() at time zone 'UTC')::timestamp) as tin \gset
select pg_temp.t_seller('g28 founding', p_tier => 'founding', p_created_at => (:'m5'::date + 10)::timestamp) as fnd \gset
select pg_temp.expect('TC-9 tindahan charged', 1, admin_charge_monthly_fees(:'tin'));
select pg_temp.expect('TC-9 founding charged', 2, admin_charge_monthly_fees(:'fnd'));
select pg_temp.expect('TC-9 amounts', array[750000, 750000, 750000]::numeric[],
  (select array_agg(amount) from public.admin_payout_deductions where seller_id in (:'tin', :'fnd')));
select pg_temp.expect('TC-9 reason', 'monthly_fee',
  (select string_agg(distinct reason, ',') from public.admin_payout_deductions where seller_id in (:'tin', :'fnd')));

-- TC-3: the admin set tindahan to 800.000 by hand -> kept; the other 3 old prices become new
update public.admin_tier_config t set monthly_fee_vnd = v.fee
  from (values ('tindahan', 800000), ('negosyo', 1200000), ('enterprise', 2200000), ('founding', 720000)) v(tier, fee)
 where t.tier = v.tier;
\ir ../../backend/supabase/migrations/20261221090000_plan_prices_t100.sql
select pg_temp.expect('TC-3 hand price kept', 'enterprise=2300000 founding=750000 negosyo=1250000 tindahan=800000',
  (select string_agg(tier || '=' || monthly_fee_vnd, ' ' order by tier) from public.admin_tier_config
    where tier in ('tindahan', 'negosyo', 'enterprise', 'founding')));

rollback;
