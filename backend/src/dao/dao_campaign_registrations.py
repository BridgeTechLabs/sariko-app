from dao.dao_base import DAOBase


class DAOCampaignRegistrations(DAOBase):
    """campaign_registrations: RLS on, no policy, so only this service-role client reads / writes it."""

    def __init__(self):
        super().__init__()
        self._table = "campaign_registrations"

    def count(self, campaign: str) -> int:
        result = (self._supabase_client.table(self._table).select("id", count="exact", head=True)
                  .eq("campaign", campaign).execute())
        return result.count or 0

    def has(self, campaign: str, column: str, value: str) -> bool:
        """A row of this campaign with column (user_id / email_normalized) = value."""
        result = (self._supabase_client.table(self._table).select("id")
                  .eq("campaign", campaign).eq(column, value).limit(1).execute())
        return bool(result.data)

    def register(self, campaign: str, user_id: str, email_normalized: str, cap: int,
                 consent_text: str, consent_locale: str) -> str:
        """'ok' | 'full' | 'duplicate', decided under a per-campaign lock in the database."""
        return self._supabase_client.rpc("register_campaign", {
            "p_campaign": campaign,
            "p_user_id": user_id,
            "p_email_normalized": email_normalized,
            "p_cap": cap,
            "p_consent_text": consent_text,
            "p_consent_locale": consent_locale,
        }).execute().data

    def create_confirmed_user(self, email: str, password: str, fullname: str) -> str:
        """A buyer account that can sign in at once (no confirmation link). Raises the Supabase auth error
        as is: callers read its .code (email_exists, validation_failed, ...)."""
        result = self._supabase_client.auth.admin.create_user({
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"fullname": fullname, "is_seller": False},   # read by trigger handle_user_create
        })
        return result.user.id

    def read(self, campaign: str, user_id: str):
        result = (self._supabase_client.table(self._table).select("activated_at")
                  .eq("campaign", campaign).eq("user_id", user_id).limit(1).execute())
        return result.data[0] if result.data else None

    def auth_email(self, user_id: str) -> str:
        return self._supabase_client.auth.admin.get_user_by_id(user_id).user.email
