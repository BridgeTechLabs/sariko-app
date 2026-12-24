begin;
-- G19 Paskulitan wave 1b (20261207120000_paskulitan_voucher_dates.sql, flow 20261204-paskulitan TC-34): on top of
-- wave 1 the migration adds the two voucher dates, drops the smallest-order key, and runs twice without error.
\ir _fixtures.sql

\ir ../../backend/supabase/migrations/20261207110000_paskulitan_registrations.sql
\ir ../../backend/supabase/migrations/20261207120000_paskulitan_voucher_dates.sql
\ir ../../backend/supabase/migrations/20261207120000_paskulitan_voucher_dates.sql
select pg_temp.expect('TC-34 two voucher dates', 2::bigint,
  (select count(*) from public.admin_settings where key in ('paskulitan_voucher_valid_from', 'paskulitan_voucher_valid_until')));
select pg_temp.expect('TC-34 no smallest order', 0::bigint,
  (select count(*) from public.admin_settings where key = 'paskulitan_min_order_vnd'));

rollback;
