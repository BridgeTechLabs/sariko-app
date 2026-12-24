from pydantic import BaseModel, Field


class RequestActivateVouchers(BaseModel):
    token: str = Field(min_length=1, max_length=100)   # the link's token (secrets.token_urlsafe(32): 43 characters)
