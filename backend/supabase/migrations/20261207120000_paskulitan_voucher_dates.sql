-- Paskulitan 2026, wave 1b: the dates the vouchers can be used (shown on the page, later the voucher validity),
-- and no smallest order any more. 99991231 = not set: the page keeps its sentence without dates.
insert into public.admin_settings (key, value, description) values
  ('paskulitan_voucher_valid_from', '20261214'::jsonb,
   'Paskulitan 2026: first day the vouchers can be used (YYYYMMDD, Vietnam date). 99991231 = not announced yet.'),
  ('paskulitan_voucher_valid_until', '20270301'::jsonb,
   'Paskulitan 2026: last day the vouchers can be used (YYYYMMDD, Vietnam date, whole day). 99991231 = not announced yet.')
on conflict (key) do nothing;

delete from public.admin_settings where key = 'paskulitan_min_order_vnd';
