-- ============================================================
-- Admin event / promotion push (flow 20261212-admin-announcements, wave B, QĐ-B1).
-- One row per send from the admin Announcements page: what was sent, to which group, by whom, and how it went.
-- Recipients are read when the admin presses Send (users.promo_push_at, wave A); no list is stored.
-- ============================================================

create table if not exists public.admin_announcements (
  id bigint generated always as identity primary key,
  kind text not null default 'promo' check (kind in ('promo')),
  audience text not null check (audience in ('buyers', 'sellers', 'everyone')),
  title_en text not null,
  body_en text not null,
  title_vi text not null,
  body_vi text not null,
  url text not null,
  actor text not null,
  people int not null,
  devices int not null,
  delivered int not null default 0,
  failed int not null default 0,
  created_at timestamptz not null default now(),
  finished_at timestamptz null
);

-- Admin backend only (service_role bypasses RLS); no policies -> anon / authenticated get nothing.
alter table public.admin_announcements enable row level security;

insert into public.admin_settings (key, value, description) values
  ('announcement_promo_max_per_day', '1'::jsonb,
   'Most event / promotion notifications admins can send per day (Vietnam time)'),
  ('announcement_send_from_hour', '8'::jsonb,
   'Earliest hour (Vietnam time) an admin can send a notification'),
  ('announcement_send_until_hour', '21'::jsonb,
   'Notifications can be sent until this hour (Vietnam time), not after')
on conflict (key) do nothing;
