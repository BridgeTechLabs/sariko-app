-- ============================================================
-- Paskulitan vouchers at sign-up (flow 20261207-voucher wave 2e, QĐ-E1 / QĐ-E2): no activation email any more.
-- A sign-up that returns 'ok' gets its vouchers in the same transaction (under the same lock), activated_at = now().
-- Same 6 arguments as before (QA SPEC 2e #1): the backend calls it unchanged, so sign-ups work between db push and the
-- new image, and after an image rollback.
-- paskulitan_voucher_count / _vnd are read here as positive whole numbers (a number or a string like "20000", matched by a
-- regex before the cast: SQL may evaluate both sides of an AND); missing, not a number or <= 0 -> 5 / 20000, so a bad setting can neither fail a sign-up nor this migration (QA SPEC 2e #2).
-- ============================================================

create or replace function public.register_campaign(p_campaign text, p_user_id uuid, p_email_normalized text, p_cap integer,
                                                    p_consent_text text, p_consent_locale text)
returns text
language plpgsql
set search_path = public
as $$
declare
  v_count integer := 5;
  v_vnd   integer := 20000;
  v_value text;
begin
  perform pg_advisory_xact_lock(hashtext('campaign_registrations:' || p_campaign));
  if exists (select 1 from public.campaign_registrations
              where campaign = p_campaign and (user_id = p_user_id or email_normalized = p_email_normalized)) then
    return 'duplicate';
  end if;
  if (select count(*) from public.campaign_registrations where campaign = p_campaign) >= p_cap then
    return 'full';
  end if;
  insert into public.campaign_registrations (campaign, user_id, email_normalized, consent_text, consent_locale, activated_at)
  values (p_campaign, p_user_id, p_email_normalized, p_consent_text, p_consent_locale,
          case when p_campaign = 'paskulitan' then now() end);
  -- Vouchers only for 'paskulitan' (its paskulitan_voucher_* settings): a later campaign calling this gets none (QA SPEC 2e #7).
  if p_campaign = 'paskulitan' then
    select value #>> '{}' into v_value from public.admin_settings where key = 'paskulitan_voucher_count';
    if v_value ~ '^[1-9][0-9]{0,8}$' then v_count := v_value::integer; end if;
    select value #>> '{}' into v_value from public.admin_settings where key = 'paskulitan_voucher_vnd';
    if v_value ~ '^[1-9][0-9]{0,8}$' then v_vnd := v_value::integer; end if;
    insert into public.vouchers (campaign, user_id, seq, value_vnd)
    select p_campaign, p_user_id, s, v_vnd from generate_series(1, v_count) s
    on conflict (campaign, user_id, seq) do nothing;
  end if;
  return 'ok';
end;
$$;

-- Backend only (unchanged; restated so this file alone shows who may call it).
revoke execute on function public.register_campaign(text, uuid, text, integer, text, text) from public, anon, authenticated;
grant execute on function public.register_campaign(text, uuid, text, integer, text, text) to service_role;

-- QĐ-E2: sign-ups made before this migration (they waited for the email) get their vouchers now, read the same way.
-- Already activated (the vouchers came from the link) stay as they are. Runs once; on conflict keeps it from doubling.
do $$
declare
  v_count integer := 5;
  v_vnd   integer := 20000;
  v_value text;
  v_rows  integer;
begin
  select value #>> '{}' into v_value from public.admin_settings where key = 'paskulitan_voucher_count';
  if v_value ~ '^[1-9][0-9]{0,8}$' then v_count := v_value::integer; end if;
  select value #>> '{}' into v_value from public.admin_settings where key = 'paskulitan_voucher_vnd';
  if v_value ~ '^[1-9][0-9]{0,8}$' then v_vnd := v_value::integer; end if;
  insert into public.vouchers (campaign, user_id, seq, value_vnd)
  select r.campaign, r.user_id, s, v_vnd
    from public.campaign_registrations r cross join generate_series(1, v_count) s
   where r.campaign = 'paskulitan' and r.activated_at is null
  on conflict (campaign, user_id, seq) do nothing;
  update public.campaign_registrations set activated_at = now()
   where campaign = 'paskulitan' and activated_at is null;
  get diagnostics v_rows = row_count;
  raise notice 'paskulitan sign-ups given their vouchers now: %', v_rows;
end;
$$;
