"""Paskulitan 2026 credit sign-up page (/paskulitan, flow 20261204-paskulitan, wave 1: the guest list, no vouchers yet).

The account is created here with the service role (email already confirmed), behind Turnstile + the admin switch + the
cap, so Supabase's own sign-up keeps "Confirm email" on (L36: a bot made ~200 accounts when it was off).
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from apis.onboarding import _error, _verify_turnstile
from core.auth import verify_token
from core.client_ip import client_ip
from core.launch import NO_DATE, shown_date
from dao.dao_admin_config import DAOAdminConfig
from dao.dao_campaign_registrations import DAOCampaignRegistrations
from schemas import Schema

router = APIRouter(prefix="/paskulitan")

CAMPAIGN = "paskulitan"

SETTINGS_DEFAULTS = {
    "paskulitan_signup_cap": 500,
    "paskulitan_voucher_vnd": 20000,
    "paskulitan_voucher_count": 5,
    "paskulitan_voucher_valid_from": NO_DATE,    # YYYYMMDD, Vietnam time; NO_DATE = not announced
    "paskulitan_voucher_valid_until": NO_DATE,
}

# Legal text, not a parameter: the row keeps the sentence it was given, so changing it here leaves old rows as they were.
CONSENT_TEXT = {
    "en-PH": "I agree to the Terms and Privacy Policy, and to emails from SariKo about my credits.",
    "vi": "Tôi đồng ý với Điều khoản và Chính sách bảo mật, và đồng ý nhận email từ SariKo về credit của tôi.",
}

GMAIL_DOMAINS = ("gmail.com", "googlemail.com")


def normalize_email(email: str):
    """One sign-up per person: lower case, no spaces, no "+tag", and for Gmail no dots. None when not one local@domain."""
    email = "".join(email.split()).lower()
    if email.count("@") != 1:
        return None
    local, domain = email.split("@")
    local = local.split("+", 1)[0]
    if domain in GMAIL_DOMAINS:
        local, domain = local.replace(".", ""), "gmail.com"
    if not local or not domain:
        return None
    return f"{local}@{domain}"


def _state(settings: dict, dao: DAOCampaignRegistrations) -> str:
    """off | full | open: the admin switch decides, no date (sariko-app voucher QD-C2)."""
    if not DAOAdminConfig().get_int_in_range("paskulitan_page_live", 1, 0, 1):
        return "off"
    return "full" if dao.count(CAMPAIGN) >= settings["paskulitan_signup_cap"] else "open"


def _require_open(settings: dict, dao: DAOCampaignRegistrations) -> None:
    state = _state(settings, dao)
    if state == "full":
        raise _error(403, "full", "All places are taken")
    if state != "open":
        raise _error(403, "not_open", "Registration is not open")


def voucher_dates(settings: dict) -> tuple:
    """(valid_from, valid_until) as "YYYY-MM-DD", or (None, None) until both are announced (NO_DATE, QA 1b #7).
    The one place the dates are read: this page and the vouchers themselves (apis/vouchers.py)."""
    valid = tuple(shown_date(settings[k]) for k in ("paskulitan_voucher_valid_from", "paskulitan_voucher_valid_until"))
    return (None, None) if None in valid else valid


@router.get("/status")
def status(locale: str = "en-PH"):
    settings = DAOAdminConfig().get_positive_ints(SETTINGS_DEFAULTS)
    valid = voucher_dates(settings)
    return {
        "state": _state(settings, DAOCampaignRegistrations()),
        "voucher_vnd": settings["paskulitan_voucher_vnd"],
        "voucher_count": settings["paskulitan_voucher_count"],
        "voucher_valid_from": valid[0],
        "voucher_valid_until": valid[1],
        "consent_text": CONSENT_TEXT.get(locale, CONSENT_TEXT["en-PH"]),
    }


@router.post("/signup", status_code=201)
def signup(body: Schema.RequestPaskulitanSignup, request: Request):
    email = "".join(body.email.split())
    email_normalized = normalize_email(email)
    if not email_normalized:
        raise _error(422, "invalid_email", "Invalid email")
    _verify_turnstile(body.turnstile_token, client_ip(request))
    dao = DAOCampaignRegistrations()
    settings = DAOAdminConfig().get_positive_ints(SETTINGS_DEFAULTS)
    _require_open(settings, dao)
    if dao.has(CAMPAIGN, "email_normalized", email_normalized):
        raise _error(409, "already_registered", "This email is already registered")
    try:
        user_id = dao.create_confirmed_user(email, body.password, body.fullname)
    except Exception as e:
        code = getattr(e, "code", None)
        if code == "email_exists":
            raise _error(409, "email_taken", "This email already has an account")
        if code == "validation_failed":
            raise _error(422, "invalid_email", "Invalid email")
        raise
    # The account stays whatever happens next: the guest can use the app and press again from the signed-in screen.
    result = dao.register(CAMPAIGN, user_id, email_normalized, settings["paskulitan_signup_cap"],
                          CONSENT_TEXT[body.locale], body.locale)
    if result == "full":
        raise _error(403, "full", "All places are taken")
    if result == "duplicate":
        raise _error(409, "already_registered", "This email is already registered")
    return {"registered": True}


@router.post("/register", status_code=201)
def register(body: Schema.RequestPaskulitanRegister, response: Response, user=Depends(verify_token)):
    dao = DAOCampaignRegistrations()
    if dao.has(CAMPAIGN, "user_id", user["id"]):
        response.status_code = 200
        return {"registered": True}
    settings = DAOAdminConfig().get_positive_ints(SETTINGS_DEFAULTS)
    _require_open(settings, dao)
    email_normalized = normalize_email(dao.auth_email(user["id"]) or "")
    if not email_normalized:
        raise _error(422, "invalid_email", "Invalid email")
    result = dao.register(CAMPAIGN, user["id"], email_normalized, settings["paskulitan_signup_cap"],
                          CONSENT_TEXT[body.locale], body.locale)
    if result == "full":
        raise _error(403, "full", "All places are taken")
    if result == "duplicate":
        if dao.has(CAMPAIGN, "user_id", user["id"]):   # the same account pressed twice at once
            response.status_code = 200
            return {"registered": True}
        raise _error(409, "already_registered", "This email is already registered")
    return {"registered": True}


@router.get("/me")
def me(user=Depends(verify_token)):
    return {"registered": DAOCampaignRegistrations().has(CAMPAIGN, "user_id", user["id"])}
