-- ============================================================
-- Seller change requests for ID / tax / bank details (flow 20261215-seller-kyc-edit, wave 1b, ADR 0007).
-- A complete group is no longer rewritten by the seller: the change waits here until an admin approves it, and
-- admin_apply_kyc_change_request then writes it in one transaction. Until then payouts keep the old account.
-- Full ID / account numbers are personal data (Decree 13): service role only, rows go with the store (cascade).
-- Column types as the real tables: seller_profiles.id uuid (20260916145930:7), onboarding_applications.id uuid
-- (20261016060000:17), onboarding_files (20261016060000:66-79), admin_payouts.seller_id uuid (20260916145939:8).
-- ============================================================

create table if not exists public.admin_kyc_change_requests (
  id uuid primary key default gen_random_uuid(),   -- the backend sets it first: the photo paths carry it
  seller_id uuid not null references public.seller_profiles (id) on delete cascade,
  status text not null default 'pending'
    check (status in ('pending', 'approved', 'rejected', 'cancelled')),
  changes jsonb not null
    check (jsonb_typeof(changes) = 'object')
    check (changes <> '{}'::jsonb)
    check (changes - array['full_name', 'date_of_birth', 'nationality', 'id_type', 'id_number', 'id_expiry_date',
                           'residential_address', 'email', 'tax_resident', 'tax_code', 'bank_name',
                           'bank_account_number', 'bank_account_holder'] = '{}'::jsonb),
  old_values jsonb not null,   -- the stored value of every changed field when sent (approve refuses if one moved)
  files jsonb not null default '[]'::jsonb check (jsonb_typeof(files) = 'array'),   -- [{storage_path, content_type, size_bytes}]
  reason text constraint admin_kyc_change_requests_reason_check
    check (status <> 'rejected' or length(btrim(coalesce(reason, ''))) > 0),
  decided_by text,
  created_at timestamptz not null default now(),
  decided_at timestamptz
);

-- One waiting request per store: a second insert (two tabs) fails with 23505.
create unique index if not exists admin_kyc_change_requests_one_pending_uidx
  on public.admin_kyc_change_requests (seller_id) where status = 'pending';

-- Backend only (service_role bypasses RLS); no policies. The default privileges grant new public tables to
-- anon / authenticated: take them back.
alter table public.admin_kyc_change_requests enable row level security;
revoke all on public.admin_kyc_change_requests from anon, authenticated;

-- Approve: applies the request in one transaction, or returns why not (nothing written then).
-- {result: ok, removed_paths} | not_found | not_pending | stale | payout_processing | photo_missing.
-- Any error (a CHECK / NOT NULL of the application) rolls everything back and the request stays pending.
-- The Admin Gateway checks the values (check_kyc) and the application status before calling it.
create or replace function public.admin_apply_kyc_change_request(p_request_id uuid, p_decided_by text)
returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  r public.admin_kyc_change_requests;
  s public.seller_profiles;
  a public.onboarding_applications;
  v_has_app boolean;
  v_key text;
  v_id_type text;
  v_photo boolean;
  v_removed text[] := '{}';
begin
  select * into r from admin_kyc_change_requests where id = p_request_id for update;
  if not found then
    return jsonb_build_object('result', 'not_found');
  end if;
  if r.status <> 'pending' then
    return jsonb_build_object('result', 'not_pending');
  end if;

  select * into s from seller_profiles where id = r.seller_id for update;
  -- The same row as the backend's read_application: the latest existing_seller row, else the latest row.
  select * into a from onboarding_applications where seller_profile_id = r.seller_id
    order by source = 'existing_seller' desc, created_at desc limit 1 for update;
  v_has_app := found;

  -- Something changed since the seller sent it (an admin KYC save, another path): refuse, the admin rejects.
  for v_key in select jsonb_object_keys(r.old_values) loop
    if coalesce(case when v_key in ('bank_name', 'bank_account_number', 'bank_account_holder', 'tax_resident')
                     then to_jsonb(s) -> v_key else to_jsonb(a) -> v_key end, 'null'::jsonb)
       <> r.old_values -> v_key then
      return jsonb_build_object('result', 'stale');
    end if;
  end loop;

  if r.changes ?| array['bank_name', 'bank_account_number', 'bank_account_holder']
     and exists (select 1 from admin_payouts where seller_id = r.seller_id and status = 'processing') then
    return jsonb_build_object('result', 'payout_processing');
  end if;

  -- A passport photo is needed for a new name / passport (same rule as the backend's needs_photo).
  v_id_type := coalesce(r.changes ->> 'id_type', a.id_type);
  v_photo := v_id_type = 'passport' and r.changes ?| array['full_name', 'id_number', 'id_type', 'id_expiry_date'];
  if v_photo and jsonb_array_length(r.files) = 0 then
    return jsonb_build_object('result', 'photo_missing');
  end if;

  -- The payout history trigger (20261215200000) labels the rows of this transaction only.
  perform set_config('sariko.change_source', 'kyc_request:' || p_request_id, true);
  -- jsonb_populate_record(<row>, changes): the row with the changed fields replaced (cast to the column types),
  -- the others as they are.
  if r.changes ?| array['bank_name', 'bank_account_number', 'bank_account_holder', 'tax_resident'] then
    update seller_profiles t
    set (bank_name, bank_account_number, bank_account_holder, tax_resident)
      = (n.bank_name, n.bank_account_number, n.bank_account_holder, n.tax_resident)
    from jsonb_populate_record(s, r.changes) n
    where t.id = r.seller_id;
  end if;
  -- The application keeps its status / submitted_at; it also holds a copy of the bank details (invoices read it).
  -- No application: seller_profiles only, never a half-filled application.
  if v_has_app then
    update onboarding_applications t
    set (full_name, date_of_birth, nationality, id_type, id_number, id_expiry_date, residential_address, email,
         tax_code, tax_resident, bank_name, bank_account_number, bank_account_holder)
      = (n.full_name, n.date_of_birth, n.nationality, n.id_type, n.id_number, n.id_expiry_date, n.residential_address,
         n.email, n.tax_code, n.tax_resident, n.bank_name, n.bank_account_number, n.bank_account_holder)
    from jsonb_populate_record(a, r.changes) n
    where t.id = a.id;
  end if;
  perform set_config('sariko.change_source', '', true);

  -- Photos: the request's photos replace every passport photo of the application (admin-added ones too);
  -- a switch to CCCD drops the passport photos (no CCCD photo is kept). The backend removes the objects after commit.
  if v_has_app and ((v_photo and jsonb_array_length(r.files) > 0) or (v_id_type = 'cccd' and r.changes ? 'id_type')) then
    with d as (delete from onboarding_files where application_id = a.id and kind = 'id_document'
               returning storage_path)
    select coalesce(array_agg(storage_path), '{}') into v_removed from d;
    if v_photo then
      insert into onboarding_files (application_id, kind, item_key, storage_path, content_type, size_bytes)
      select a.id, 'id_document', null, f ->> 'storage_path', f ->> 'content_type', (f ->> 'size_bytes')::integer
      from jsonb_array_elements(r.files) f;
    end if;
  end if;

  update admin_kyc_change_requests set status = 'approved', decided_by = p_decided_by, decided_at = now()
  where id = p_request_id;
  return jsonb_build_object('result', 'ok', 'removed_paths', to_jsonb(v_removed));
end $$;

-- Only the backend may call it: Supabase grants anon / authenticated on new public functions, and PostgREST
-- would expose it at /rest/v1/rpc/admin_apply_kyc_change_request.
revoke execute on function public.admin_apply_kyc_change_request(uuid, text) from public, anon, authenticated;
grant execute on function public.admin_apply_kyc_change_request(uuid, text) to service_role;

insert into public.admin_settings (key, value, description) values
  ('seller_kyc_edit_requests_per_day', '3'::jsonb,
   'How many change requests (ID, tax, bank) one seller can send per day, cancelled ones included')
on conflict (key) do nothing;
