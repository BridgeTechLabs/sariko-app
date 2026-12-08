-- Paskulitan 2026, wave 2c: the admin switch of the sign-up page replaces its two sign-up dates (sariko-app voucher QD-C1).
-- 1 because the page is open on PROD. paskulitan_open_from / paskulitan_open_until stay in the table until T226.
insert into public.admin_settings (key, value, description) values
  ('paskulitan_page_live', '1'::jsonb,
   'Paskulitan 2026: 1 = the sign-up page takes sign-ups (until the place limit); 0 = it shows "Registration is not open".')
on conflict (key) do nothing;
