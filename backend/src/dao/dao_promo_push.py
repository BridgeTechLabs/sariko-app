from dao.dao_base import DAOBase


class DAOPromoPush(DAOBase):
    """users.promo_push_at (event / promotion push on since) + history_promo_push_consent (RLS on, no policy)."""

    def is_on(self, user_id: str) -> bool:
        result = (self._supabase_client.table("users").select("promo_push_at")
                  .eq("id", user_id).limit(1).execute())
        return bool(result.data and result.data[0]["promo_push_at"])

    def count_changes_since(self, user_id: str, since: str) -> int:
        result = (self._supabase_client.table("history_promo_push_consent").select("id", count="exact", head=True)
                  .eq("user_id", user_id).gte("created_at", since).execute())
        return result.count or 0

    def switch(self, user_id: str, on: bool, now: str) -> bool:
        """True when this call changed the state: the update only matches a row in the other state, so two
        presses at once change it (and write history) once."""
        query = self._supabase_client.table("users").update({"promo_push_at": now if on else None}).eq("id", user_id)
        query = query.is_("promo_push_at", "null") if on else query.not_.is_("promo_push_at", "null")
        return bool(query.execute().data)

    def add_history(self, user_id: str, on: bool, locale: str, consent_text: str, source: str) -> None:
        self._supabase_client.table("history_promo_push_consent").insert({
            "user_id": user_id, "opted_in": on, "locale": locale, "consent_text": consent_text, "source": source,
        }).execute()
