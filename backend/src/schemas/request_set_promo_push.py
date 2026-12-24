from typing import Literal

from pydantic import BaseModel, StrictBool

from schemas.request_paskulitan import Locale


class RequestSetPromoPush(BaseModel):
    """No consent text from the client: the server keeps the sentence (apis/users.py PROMO_PUSH_CONSENT_TEXT)."""
    on: StrictBool
    locale: Locale
    source: Literal["account", "seller_settings", "invite_order", "invite_paskulitan"]
