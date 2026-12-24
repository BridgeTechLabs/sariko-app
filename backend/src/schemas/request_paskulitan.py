from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

# Plain constraints, no field_validator: a validator's ValueError makes main.py's 422 handler answer 500.
Locale = Literal["en-PH", "vi"]


class RequestPaskulitanSignup(BaseModel):
    fullname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=72)   # same 8 as the app's sign-up form; 72 = bcrypt limit
    consent: Literal[True]
    locale: Locale
    turnstile_token: str = Field(max_length=2048)


class RequestPaskulitanRegister(BaseModel):
    consent: Literal[True]
    locale: Locale
