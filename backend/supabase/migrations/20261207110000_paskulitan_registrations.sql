-- ============================================================
-- Campaign sign-ups (flow 20261204-paskulitan): the guest list of an event, one row per account and per
-- normalised email. Written only by the backend (service role) through register_campaign; RLS on, no policy.
-- Wave 2 (vouchers) adds its activation columns here.
-- ============================================================

create table if not exists public.campaign_registrations (
  id               bigint generated always as identity primary key,
  campaign         text not null,
  user_id          uuid not null references auth.users (id) on delete cascade,
  email_normalized text not null,
  consent_text     text not null,           -- the exact sentence the page showed (Decree 356 Art 6: what was agreed)
  consent_locale   text not null check (consent_locale in ('en-PH', 'vi')),
  consent_at       timestamptz not null default now(),
  unique (campaign, user_id),
  unique (campaign, email_normalized)
);

alter table public.campaign_registrations enable row level security;

-- Cap check and insert under one per-campaign lock, so two sign-ups at once can't both take the last place.
-- 'duplicate' (account or normalised email already in) wins over 'full'.
create or replace function public.register_campaign(p_campaign text, p_user_id uuid, p_email_normalized text,
                                                    p_cap integer, p_consent_text text, p_consent_locale text)
returns text
language plpgsql
security invoker
set search_path = public
as $$
begin
  perform pg_advisory_xact_lock(hashtext('campaign_registrations:' || p_campaign));
  if exists (select 1 from public.campaign_registrations
              where campaign = p_campaign and (user_id = p_user_id or email_normalized = p_email_normalized)) then
    return 'duplicate';
  end if;
  if (select count(*) from public.campaign_registrations where campaign = p_campaign) >= p_cap then
    return 'full';
  end if;
  insert into public.campaign_registrations (campaign, user_id, email_normalized, consent_text, consent_locale)
  values (p_campaign, p_user_id, p_email_normalized, p_consent_text, p_consent_locale);
  return 'ok';
end;
$$;

-- Only the backend may call it: Supabase grants anon / authenticated on new public functions, and PostgREST
-- would expose it at /rest/v1/rpc/register_campaign to anyone holding the publishable key.
revoke execute on function public.register_campaign(text, uuid, text, integer, text, text) from public, anon, authenticated;
grant execute on function public.register_campaign(text, uuid, text, integer, text, text) to service_role;

insert into public.admin_settings (key, value, description) values
  ('paskulitan_signup_cap', '500'::jsonb,
   'Paskulitan 2026: most sign-ups for the credits in total. When reached, the page shows that all places are taken.'),
  ('paskulitan_open_from', '20261208'::jsonb,
   'Paskulitan 2026: first day the sign-up page is open (YYYYMMDD, Vietnam time, from 00:00).'),
  ('paskulitan_open_until', '20261220'::jsonb,
   'Paskulitan 2026: last day the sign-up page is open (YYYYMMDD, Vietnam time, until 23:59). Set to yesterday to close the page at once.'),
  ('paskulitan_voucher_vnd', '20000'::jsonb,
   'Paskulitan 2026: value of one voucher in VND.'),
  ('paskulitan_voucher_count', '5'::jsonb,
   'Paskulitan 2026: number of vouchers each person gets.'),
  ('paskulitan_min_order_vnd', '150000'::jsonb,
   'Paskulitan 2026: smallest order in VND that can use one voucher.')
on conflict (key) do nothing;
