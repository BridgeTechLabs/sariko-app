from datetime import datetime, timezone

from dao.dao_base import DAOBase


class DAOVouchers(DAOBase):
    """vouchers + voucher_claims (flow 20261207-voucher, ADR 0006): RLS on, no policy, so only this service-role client
    reads / writes them. A voucher has no status: the order that points at it (orders.voucher_id) says it."""

    def read(self, voucher_id: str, user_id: str):
        result = (self._supabase_client.table("vouchers").select("id, campaign, value_vnd")
                  .eq("id", voucher_id).eq("user_id", user_id).limit(1).execute())
        return result.data[0] if result.data else None

    def read_wallet(self, user_id: str) -> list:
        """The user's vouchers, each with its live order (not cancelled: at most one, orders_voucher_live) or None."""
        vouchers = (self._supabase_client.table("vouchers").select("id, campaign, seq, value_vnd")
                    .eq("user_id", user_id).order("seq").execute()).data or []
        if not vouchers:
            return []
        orders = (self._supabase_client.table("orders").select("id, voucher_id, payment_status")
                  .in_("voucher_id", [v["id"] for v in vouchers]).neq("status", "cancelled").execute()).data or []
        live = {o["voucher_id"]: o for o in orders}
        return [v | {"order": live.get(v["id"])} for v in vouchers]

    def claim_phone(self, campaign: str, phone: str, user_id: str) -> str:
        """Layer 1: the account that owns this phone for the campaign: user_id if it was free (now taken), else the
        first account's. The primary key decides between two accounts at once."""
        table = self._supabase_client.table("voucher_claims")
        table.upsert({"campaign": campaign, "kind": "phone", "value": phone, "user_id": user_id},
                     on_conflict="campaign,kind,value", ignore_duplicates=True).execute()
        result = table.select("user_id").eq("campaign", campaign).eq("kind", "phone").eq("value", phone).execute()
        return result.data[0]["user_id"]

    def claimed_phones(self, campaign: str, user_id: str) -> set:
        result = (self._supabase_client.table("voucher_claims").select("value")
                  .eq("campaign", campaign).eq("kind", "phone").eq("user_id", user_id).execute())
        return {r["value"] for r in result.data or []}

    def activate(self, token_hash: str, count: int, value_vnd: int):
        """The sign-up's normalised email, or None for an unknown token. Gives its vouchers once (activate_campaign_vouchers)."""
        return self._supabase_client.rpc("activate_campaign_vouchers", {
            "p_token_hash": token_hash, "p_count": count, "p_value_vnd": value_vnd}).execute().data

    def count_orders_since(self, since: datetime) -> int:
        """Orders with a voucher made since `since` (any status). orders.created_at is UTC without a time zone."""
        naive = since.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
        result = (self._supabase_client.table("orders").select("id", count="exact", head=True)
                  .not_.is_("voucher_id", "null").gte("created_at", naive).execute())
        return result.count or 0
