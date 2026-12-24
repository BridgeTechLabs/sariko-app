-- ============================================================
-- Admin: take back a Paskulitan guest's vouchers, or delete the sign-up (flow 20261207-voucher wave 2f, QĐ-F1 / QĐ-F2).
-- One call = one transaction: unused vouchers deleted, the sign-up deleted when asked, one history_admin_actions row.
-- A voucher in an order that is not cancelled stays (same rule as the orders_voucher_live index). voucher_claims are
-- not touched: the phone stays with the old account (QĐ-F3).
-- Returns {user_id, vouchers_deleted, vouchers_kept, registration_deleted} (user_id: the one account the admin backend may
-- delete next, QĐ-F8a), or {reason: not_found} (nothing written) when the id is
-- not a 'paskulitan' sign-up. Not security definer: service_role has the rights, anon / authenticated get no execute.
-- ============================================================

create or replace function public.admin_paskulitan_remove(p_registration_id bigint, p_delete_registration boolean,
                                                          p_actor text, p_reason text)
returns jsonb
language plpgsql
set search_path = public
as $$
declare
  r         public.campaign_registrations%rowtype;
  v_deleted integer;
  v_kept    integer;
begin
  -- the lock register_campaign takes: a delete and a new sign-up of the same guest don't interleave
  perform pg_advisory_xact_lock(hashtext('campaign_registrations:paskulitan'));
  select * into r from public.campaign_registrations where id = p_registration_id and campaign = 'paskulitan';
  if not found then
    return jsonb_build_object('reason', 'not_found');
  end if;
  -- An order being written with one of these vouchers holds a KEY SHARE lock on it: wait for it to commit, so the delete
  -- below (a new snapshot) sees that order and keeps the voucher. An order starting after this lock fails on the FK instead.
  perform 1 from public.vouchers where campaign = 'paskulitan' and user_id = r.user_id for update;
  delete from public.vouchers v
   where v.campaign = 'paskulitan' and v.user_id = r.user_id
     and not exists (select 1 from public.orders o where o.voucher_id = v.id and o.status <> 'cancelled');
  get diagnostics v_deleted = row_count;
  select count(*) into v_kept from public.vouchers where campaign = 'paskulitan' and user_id = r.user_id;
  if p_delete_registration then
    delete from public.campaign_registrations where id = r.id;
  end if;
  insert into public.history_admin_actions (action, actor, params, result)
  values (case when p_delete_registration then 'paskulitan_delete_registration' else 'paskulitan_revoke_vouchers' end,
          p_actor,
          jsonb_build_object('registration_id', r.id, 'user_id', r.user_id, 'email', r.email_normalized, 'reason', p_reason,
                             'consent_at', r.consent_at, 'consent_locale', r.consent_locale),
          jsonb_build_object('vouchers_deleted', v_deleted, 'vouchers_kept', v_kept));
  return jsonb_build_object('user_id', r.user_id, 'vouchers_deleted', v_deleted, 'vouchers_kept', v_kept,
                            'registration_deleted', p_delete_registration);
end;
$$;

-- Supabase grants anon / authenticated on new public functions: admin backend only.
revoke execute on function public.admin_paskulitan_remove(bigint, boolean, text, text) from public, anon, authenticated;
grant execute on function public.admin_paskulitan_remove(bigint, boolean, text, text) to service_role;
