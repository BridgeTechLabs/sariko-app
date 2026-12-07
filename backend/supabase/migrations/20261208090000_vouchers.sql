-- ============================================================
-- Paskulitan vouchers at checkout (flow 20261207-voucher wave 2a, ADR 0006).
-- A voucher has no status column: it is "in use" while an order that is not cancelled points at it
-- (unique index orders_voucher_live), so every cancel path in both repos gives it back without a line of their code.
-- New tables: RLS on, no policy (backend / service role only).
-- ============================================================

create table if not exists public.vouchers (
  id         uuid primary key default gen_random_uuid(),
  campaign   text not null,
  user_id    uuid not null references auth.users (id) on delete cascade,
  seq        smallint not null check (seq >= 1),
  value_vnd  integer not null check (value_vnd > 0),   -- paskulitan_voucher_vnd when it was given
  created_at timestamptz not null default now(),
  unique (campaign, user_id, seq)
);
alter table public.vouchers enable row level security;

-- Layer 1: a receiver phone (E.164) belongs to the first account that used a voucher of the campaign with it.
-- user_id has no foreign key on purpose: deleting the account must not free the phone for a new account.
create table if not exists public.voucher_claims (
  campaign   text not null,
  kind       text not null check (kind = 'phone'),
  value      text not null,
  user_id    uuid not null,
  created_at timestamptz not null default now(),
  primary key (campaign, kind, value)
);
alter table public.voucher_claims enable row level security;

-- Layer 2: the vouchers open only from the link in our email. Only the sha256 of the token is kept.
alter table public.campaign_registrations
  add column if not exists activation_token_hash text unique,
  add column if not exists activation_email_sent_at timestamptz,
  add column if not exists activated_at timestamptz;

-- total_amount keeps its meaning "what VNPay takes" = subtotal + delivery fee - discount_amount (QĐ-V1).
-- Same type as subtotal. CHECK total: 0 old orders break it on PROD and DEV (V22, 07/12), so it is validated.
alter table public.orders
  add column if not exists voucher_id uuid references public.vouchers (id) on delete set null,
  add column if not exists discount_amount numeric not null default 0;
alter table public.orders drop constraint if exists orders_discount_amount_check;
alter table public.orders add constraint orders_discount_amount_check
  check (discount_amount >= 0 and discount_amount <= subtotal);
alter table public.orders drop constraint if exists orders_total_amount_check;
alter table public.orders add constraint orders_total_amount_check
  check (total_amount = subtotal + coalesce(delivery_fee, 0) - discount_amount);
create unique index if not exists orders_voucher_live on public.orders (voucher_id)
  where voucher_id is not null and status <> 'cancelled';

-- The link in the email: mark the sign-up activated and give its vouchers. Pressing it again (or in two tabs) adds
-- nothing. Returns the sign-up's normalised email (the page masks it), or null for an unknown token.
create or replace function public.activate_campaign_vouchers(p_token_hash text, p_count integer, p_value_vnd integer)
returns text
language plpgsql
security invoker
set search_path = public
as $$
declare
  r public.campaign_registrations;
begin
  update public.campaign_registrations set activated_at = coalesce(activated_at, now())
   where activation_token_hash = p_token_hash
  returning * into r;
  if not found then
    return null;
  end if;
  insert into public.vouchers (campaign, user_id, seq, value_vnd)
  select r.campaign, r.user_id, s, p_value_vnd from generate_series(1, p_count) s
  on conflict (campaign, user_id, seq) do nothing;
  return r.email_normalized;
end;
$$;

-- Backend only: Supabase grants new public functions to anon / authenticated (PostgREST /rest/v1/rpc).
revoke execute on function public.activate_campaign_vouchers(text, integer, integer) from public, anon, authenticated;
grant execute on function public.activate_campaign_vouchers(text, integer, integer) to service_role;

insert into public.admin_settings (key, value, description) values
  ('paskulitan_voucher_enabled', '0'::jsonb,
   'Paskulitan 2026: 1 = buyers can use their vouchers at checkout; 0 = off. Orders already made keep their voucher.'),
  ('vnpay_min_amount_vnd', '10000'::jsonb,
   'Smallest amount in VND a VNPay payment may have (measured on the VNPay sandbox 07/12/2026: 9,999 refused, 10,000 accepted). A voucher never brings an order below it.'),
  ('paskulitan_voucher_alert_per_hour', '30'::jsonb,
   'Paskulitan 2026: when more orders with a voucher are made within one hour, the ops Zalo group gets one message (at most one an hour).')
on conflict (key) do nothing;
