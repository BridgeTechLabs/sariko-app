-- T256 (flow 20261222-commission-override, QĐ-3 + A3 + A7 of audit-t257): every rate is a fraction 0..1, and no
-- write path (admin, onboarding, Studio, hand SQL) can store 1.5 = 150 % again. Plain CHECKs (not NOT VALID): a
-- row already out of range makes this migration fail, so the PROD data fix (sql/t256-prod-fix.sql in the hub) runs
-- before this reaches PROD. pg_constraint read on PROD and DEV 22/12: no check on these columns yet.
alter table public.seller_profiles
  add constraint seller_profiles_commission_rate_override_check check (commission_rate_override between 0 and 1);

alter table public.orders
  add constraint orders_commission_rate_check check (commission_rate between 0 and 1),
  add constraint orders_payout_amount_check check (payout_amount >= 0),   -- a rate above ~91 % gave a negative payout
  add constraint orders_tax_rates_check check (vat_rate between 0 and 1 and wh_vat_rate between 0 and 1
                                               and wh_pit_rate between 0 and 1);

alter table public.admin_tier_config
  add constraint admin_tier_config_commission_rate_check check (commission_rate between 0 and 1),
  add constraint admin_tier_config_monthly_fee_vnd_check check (monthly_fee_vnd >= 0 and monthly_fee_vnd = trunc(monthly_fee_vnd));

-- annual_revenue_threshold is an amount in VND; every other key is a rate.
alter table public.admin_tax_config
  add constraint admin_tax_config_rate_check check (case when key = 'annual_revenue_threshold' then rate >= 0
                                                         else rate between 0 and 1 end);

alter table public.refunds
  add constraint refunds_amount_check check (amount > 0);
