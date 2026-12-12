-- ============================================================
-- Event / promotion push: the person's own opt-in (flow 20261212-admin-announcements, wave A, QĐ-A1).
-- users.promo_push_at = current state (null = off, else when it was last turned on), read when an admin sends.
-- history_promo_push_consent = proof of each on / off (when, which sentence, which language, where it was pressed);
-- rows go only with the account (cascade).
-- ============================================================

alter table public.users add column if not exists promo_push_at timestamptz null;

create table if not exists public.history_promo_push_consent (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.users (id) on delete cascade,
  opted_in boolean not null,
  locale text not null check (locale in ('en-PH', 'vi')),
  consent_text text not null,
  source text not null check (source in ('account', 'seller_settings', 'invite_order', 'invite_paskulitan')),
  created_at timestamptz not null default now()
);

create index if not exists history_promo_push_consent_user_created_idx
  on public.history_promo_push_consent (user_id, created_at);

-- Backend-only table (service_role bypasses RLS); no policies -> anon / authenticated get nothing.
alter table public.history_promo_push_consent enable row level security;

insert into public.admin_settings (key, value, description) values
  ('promo_push_changes_per_day', '20'::jsonb,
   'Most times a person can turn event and promotion notifications on or off per day')
on conflict (key) do nothing;
