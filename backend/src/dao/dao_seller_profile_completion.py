from datetime import datetime, timezone
from typing import Optional

from dao.dao_base import DAOBase

SELLER_FIELDS = ("id, user_id, store_name, tier, phone, address, lat, lon, bank_name, bank_account_number, "
                 "bank_account_holder, tax_resident")
APP_FIELDS = (
    "id, status, source, created_at, full_name, date_of_birth, nationality, id_type, id_number, "
    "id_expiry_date, email, residential_address, tax_code, tax_resident, agreement_version, "
    "personal_data_consent_at, signature_name, agreed_at"
)
REQUEST_FIELDS = "id, seller_id, status, changes, old_values, files, reason, decided_by, created_at, decided_at"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DAOSellerProfileCompletion(DAOBase):
    """Existing seller's profile (spec docs/dev/seller-profile-completion): operational fields
    in seller_profiles, identity / tax / agreement in onboarding_applications."""

    def read_seller(self, value: str, column: str = "user_id") -> Optional[dict]:
        result = (
            self._supabase_client.table("seller_profiles")
            .select(SELLER_FIELDS).eq(column, value).maybe_single().execute()
        )
        return result.data if result and result.data else None

    def read_user_email(self, user_id: str) -> Optional[str]:
        result = self._supabase_client.table("users").select("email").eq("id", user_id).maybe_single().execute()
        return result.data.get("email") if result and result.data else None

    def read_application(self, seller_id: str) -> Optional[dict]:
        """The seller's KYC row: the in-app one if any, else the latest /join one the admin linked."""
        rows = (
            self._supabase_client.table("onboarding_applications")
            .select(APP_FIELDS).eq("seller_profile_id", seller_id)
            .order("created_at", desc=True).execute()
        ).data or []
        return next((r for r in rows if r["source"] == "existing_seller"), rows[0] if rows else None)

    def list_id_documents(self, application_id: str) -> list:
        return (
            self._supabase_client.table("onboarding_files")
            .select("id, storage_path, content_type").eq("application_id", application_id).eq("kind", "id_document")
            .order("created_at").execute()
        ).data or []

    def count_id_documents(self, application_id: str) -> int:
        return len(self.list_id_documents(application_id))

    def create_application(self, data: dict) -> dict:
        return self._supabase_client.table("onboarding_applications").insert(data).execute().data[0]

    def update_application(self, application_id: str, data: dict) -> None:
        self._supabase_client.table("onboarding_applications").update(data).eq("id", application_id).execute()

    def update_seller(self, seller_id: str, data: dict) -> None:
        self._supabase_client.table("seller_profiles").update(data).eq("id", seller_id).execute()

    def create_file(self, data: dict) -> dict:
        return self._supabase_client.table("onboarding_files").insert(data).execute().data[0]

    def delete_file(self, file_id: str) -> None:
        self._supabase_client.table("onboarding_files").delete().eq("id", file_id).execute()

    # Change requests of complete groups (docs/dev/20261215-seller-kyc-edit QĐ-1b.1): service role only.
    def _requests(self):
        return self._supabase_client.table("admin_kyc_change_requests")

    def latest_change_request(self, seller_id: str, status: str = None) -> Optional[dict]:
        q = self._requests().select(REQUEST_FIELDS).eq("seller_id", seller_id)
        rows = (q.eq("status", status) if status else q).order("created_at", desc=True).limit(1).execute().data
        return rows[0] if rows else None

    def read_change_request(self, request_id: str) -> Optional[dict]:
        rows = self._requests().select(REQUEST_FIELDS).eq("id", request_id).execute().data
        return rows[0] if rows else None

    def count_change_requests_since(self, seller_id: str, since: str) -> int:
        return self._requests().select("id", count="exact").eq("seller_id", seller_id).gte("created_at", since).execute().count

    def create_change_request(self, data: dict) -> None:
        self._requests().insert(data).execute()

    def _decide(self, request_id: str, data: dict, **match) -> list:
        """Only a pending request changes; returns the rows changed (none = not pending any more)."""
        q = self._requests().update(data).eq("id", request_id).eq("status", "pending")
        for col, value in match.items():
            q = q.eq(col, value)
        return q.execute().data or []

    def update_change_request_files(self, request_id: str, files: list) -> list:
        return self._decide(request_id, {"files": files})

    def cancel_change_request(self, request_id: str, seller_id: str) -> list:
        return self._decide(request_id, {"status": "cancelled", "decided_at": _now()}, seller_id=seller_id)

    def reject_change_request(self, request_id: str, decided_by: str, reason: str) -> list:
        return self._decide(request_id, {"status": "rejected", "reason": reason, "decided_by": decided_by,
                                         "decided_at": _now()})

    def apply_change_request(self, request_id: str, decided_by: str) -> dict:
        return self._supabase_client.rpc("admin_apply_kyc_change_request",
                                         {"p_request_id": request_id, "p_decided_by": decided_by}).execute().data

    def list_change_requests(self, status: str) -> list:
        """Newest first, at most 100 (the admin queue)."""
        q = self._requests().select(REQUEST_FIELDS + ", seller_profiles(store_name)")
        return ((q.eq("status", status) if status else q).order("created_at", desc=True).limit(100).execute()).data or []

    def count_payouts(self, seller_id: str, status: str) -> int:
        return (self._supabase_client.table("admin_payouts").select("id", count="exact")
                .eq("seller_id", seller_id).eq("status", status).execute()).count
