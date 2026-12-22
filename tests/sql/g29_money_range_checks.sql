begin;
-- G29 money range checks (20261222182521_money_range_checks.sql, flow 20261222-commission-override T256): a rate
-- outside 0..1, a negative payout, a fractional monthly fee or a refund of 0 is refused by the database, whatever
-- writes it. Runs after the migration (pipeline order); the store and order are TEST rows, rolled back.
\ir _fixtures.sql

select pg_temp.t_seller('g29') as sid \gset
select pg_temp.t_order(:'sid', 100000, p_commission => 17000, p_vat => 1700) as oid \gset

-- TC-6: override 1.5 (150 %) refused; 0, 1, 0.015 and NULL (= the plan's rate) accepted
select pg_temp.expect_error('TC-6 override 1.5', format('update public.seller_profiles set commission_rate_override = 1.5 where id = %L', :'sid'), '%seller_profiles_commission_rate_override_check%');
select pg_temp.expect_error('TC-6 override -0.01', format('update public.seller_profiles set commission_rate_override = -0.01 where id = %L', :'sid'), '%seller_profiles_commission_rate_override_check%');
update public.seller_profiles set commission_rate_override = 0 where id = :'sid';
update public.seller_profiles set commission_rate_override = 1 where id = :'sid';
update public.seller_profiles set commission_rate_override = 0.015 where id = :'sid';
update public.seller_profiles set commission_rate_override = null where id = :'sid';

-- TC-7: an order rate of 2 refused on update and on insert
select pg_temp.expect_error('TC-7 order rate 2', format('update public.orders set commission_rate = 2 where id = %L', :'oid'), '%orders_commission_rate_check%');
select pg_temp.expect_error('TC-7 insert rate 2', format(
  'insert into public.orders (user_id, seller_id, total_amount, subtotal, commission_rate, commission_amount, vat_amount, payout_amount, delivery_method, status, note)
   select user_id, seller_id, 100000, 100000, 2, 0, 0, 0, ''pickup'', ''pending'', ''TEST sql g29'' from public.orders where id = %L', :'oid'), '%orders_commission_rate_check%');
select pg_temp.expect_error('TC-7 vat rate 10', format('update public.orders set vat_rate = 10 where id = %L', :'oid'), '%orders_tax_rates_check%');

-- TC-20: a negative payout refused
select pg_temp.expect_error('TC-20 payout -1', format('update public.orders set payout_amount = -1 where id = %L', :'oid'), '%orders_payout_amount_check%');

-- TC-21: a plan rate typed as 19 (meant 19 %) refused; a fee with decimals refused
select pg_temp.expect_error('TC-21 tier rate 19', 'update public.admin_tier_config set commission_rate = 19 where tier = ''community''', '%admin_tier_config_commission_rate_check%');
select pg_temp.expect_error('TC-21 fee 0.5', 'update public.admin_tier_config set monthly_fee_vnd = 750000.5 where tier = ''community''', '%admin_tier_config_monthly_fee_vnd_check%');

-- A7: tax rate 10 (meant 10 %) refused; the yearly threshold is an amount and may be large
select pg_temp.expect_error('A7 vat 10', 'update public.admin_tax_config set rate = 10 where key = ''vat_rate''', '%admin_tax_config_rate_check%');
update public.admin_tax_config set rate = 500000000 where key = 'annual_revenue_threshold';
select pg_temp.expect_error('A7 refund 0', 'update public.refunds set amount = 0 where id = (select id from public.refunds limit 1)', '%refunds_amount_check%');

rollback;
