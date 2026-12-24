-- ============================================================
-- Payout info history (flow 20261215-seller-kyc-edit, wave 1a, ADR 0007 section 6; T140).
-- Every change of a store's bank details or tax residency (the 4 columns payouts and withholding read) is kept
-- as one row: old / new values, where it came from, when. A trigger writes it, so every path that writes these
-- columns (admin onboarding, Admin Gateway KYC save, the seller's missing-section form, later the approve function)
-- is covered without code changes. No backfill: history starts when this runs.
-- Full account numbers are personal data (Decree 13): service role only, rows go with the store (cascade).
-- ============================================================

create table if not exists public.history_seller_payout_info (
  id bigint generated always as identity primary key,
  seller_id uuid not null references public.seller_profiles (id) on delete cascade,
  old jsonb null,          -- null on INSERT
  new jsonb not null,
  source text not null,    -- 'direct', or what the writer set in sariko.change_source for its transaction
  changed_at timestamptz not null default now()
);

create index if not exists history_seller_payout_info_changed_idx
  on public.history_seller_payout_info (changed_at desc);
create index if not exists history_seller_payout_info_seller_changed_idx
  on public.history_seller_payout_info (seller_id, changed_at desc);

-- Backend only (service_role bypasses RLS); no policies. DEV has no ensure_rls trigger, so enable it here.
alter table public.history_seller_payout_info enable row level security;
-- The default privileges grant new public tables to anon / authenticated: take them back, so RLS is not the only
-- thing between them and full account numbers.
revoke all on public.history_seller_payout_info from anon, authenticated;

create or replace function public.log_seller_payout_info() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  v_new jsonb := jsonb_build_object('bank_name', new.bank_name, 'bank_account_number', new.bank_account_number,
                                    'bank_account_holder', new.bank_account_holder, 'tax_resident', new.tax_resident);
  v_old jsonb;
begin
  if tg_op = 'UPDATE' then
    v_old := jsonb_build_object('bank_name', old.bank_name, 'bank_account_number', old.bank_account_number,
                                'bank_account_holder', old.bank_account_holder, 'tax_resident', old.tax_resident);
    if v_old = v_new then  -- same as "none of the 4 is distinct from": json null = json null
      return null;
    end if;
  elsif new.bank_name is null and new.bank_account_number is null
        and new.bank_account_holder is null and new.tax_resident is null then
    return null;
  end if;
  insert into public.history_seller_payout_info (seller_id, old, new, source)
  values (new.id, v_old, v_new, coalesce(nullif(current_setting('sariko.change_source', true), ''), 'direct'));
  return null;
end $$;

revoke execute on function public.log_seller_payout_info() from public, anon, authenticated;

drop trigger if exists on_seller_payout_info_change on public.seller_profiles;
create trigger on_seller_payout_info_change
  after insert or update of bank_name, bank_account_number, bank_account_holder, tax_resident
  on public.seller_profiles
  for each row execute function public.log_seller_payout_info();

insert into public.admin_settings (key, value, description) values
  ('payout_info_change_days', '7'::jsonb,
   'Days the admin Seller management card looks back for stores that changed their bank details')
on conflict (key) do nothing;
