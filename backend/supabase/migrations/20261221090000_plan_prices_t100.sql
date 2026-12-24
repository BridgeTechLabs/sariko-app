-- T100 (flow 20261221-plan-prices): seller plan prices as in Seller Agreement 20261023, the fees page and the
-- Seller Briefing (monthly, VND, excluding VAT). Only a row still at the old price changes: a price the admin
-- already changed in Settings is kept, and a database already on the new prices (DEV) changes nothing.
update public.admin_tier_config t
   set monthly_fee_vnd = v.new_fee
  from (values ('tindahan', 720000, 750000), ('negosyo', 1200000, 1250000),
               ('enterprise', 2200000, 2300000), ('founding', 720000, 750000)) as v(tier, old_fee, new_fee)
 where t.tier = v.tier
   and t.monthly_fee_vnd = v.old_fee;
