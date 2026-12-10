"""Paskulitan vouchers (flow 20261207-voucher wave 2a, ADR 0006): the wallet, the activation link, and the check +
discount at order creation (create_order calls apply_voucher).

A voucher has no status column. Its state is read from the order that points at it: an order not cancelled holds it
(unpaid = on hold, paid = used); any cancel frees it, and it can be used again while today <= valid_until."""
import hashlib
import logging
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException

from apis.onboarding import _error
from apis.paskulitan import SETTINGS_DEFAULTS as SIGNUP_DEFAULTS, voucher_dates
from core.auth import verify_token
from core.phone import to_e164_vn
from core.store_hours import VN_TZ
from dao.dao_admin_config import DAOAdminConfig
from dao.dao_campaign_registrations import DAOCampaignRegistrations
from dao.dao_users import DAOUsers
from dao.dao_vouchers import DAOVouchers
from schemas import Schema

router = APIRouter(prefix="/vouchers")
logger = logging.getLogger(__name__)

CAMPAIGN = "paskulitan"

# The dates come from the sign-up page's settings (one source: NO_DATE there = not announced = no voucher can be used).
SETTINGS_DEFAULTS = {k: SIGNUP_DEFAULTS[k] for k in ("paskulitan_voucher_vnd", "paskulitan_voucher_count",
                     "paskulitan_voucher_valid_from", "paskulitan_voucher_valid_until")} | {"vnpay_min_amount_vnd": 10000}


def settings() -> dict:
    """The voucher settings, with valid_from / valid_until as dates (both None until announced) and `enabled`
    (paskulitan_voucher_enabled 0 / 1)."""
    config = DAOAdminConfig()
    s = config.get_positive_ints(SETTINGS_DEFAULTS)
    try:
        dates = [d and date.fromisoformat(d) for d in voucher_dates(s)]
    except ValueError:   # not a real day (20261399): no voucher works until it is fixed
        logger.error(f"[Vouchers] voucher dates {s['paskulitan_voucher_valid_from']} / {s['paskulitan_voucher_valid_until']} are not YYYYMMDD days")
        dates = [None, None]
    s["paskulitan_voucher_valid_from"], s["paskulitan_voucher_valid_until"] = dates
    s["enabled"] = config.get_int_in_range("paskulitan_voucher_enabled", 0, 0, 1) == 1
    return s


def today() -> date:
    return datetime.now(VN_TZ).date()


def state(voucher: dict, s: dict, day: date) -> str:
    """not_yet | ready | on_hold (an unpaid order holds it) | used (a paid order) | expired."""
    order = voucher.get("order")
    if order:
        return "used" if order["payment_status"] == "paid" else "on_hold"
    if not s["paskulitan_voucher_valid_from"] or day < s["paskulitan_voucher_valid_from"]:
        return "not_yet"
    return "expired" if day > s["paskulitan_voucher_valid_until"] else "ready"


def discount(value_vnd: int, subtotal: Decimal, delivery_fee, vnpay_min: int) -> Decimal:
    """QĐ-V4 (Jack 07/12): dishes only, never the delivery fee, and VNPay still gets at least its minimum."""
    fee = Decimal(str(delivery_fee or 0))
    return min(Decimal(value_vnd), subtotal, subtotal + fee - vnpay_min)


def not_applicable(message: str) -> HTTPException:
    return _error(400, "voucher_not_applicable", message)


def apply_voucher(voucher_id: str, user_id: str, seller_info: dict, subtotal: Decimal, delivery_fee,
                  receiver_phone) -> dict:
    """{voucher_id, discount_amount} for the new order, or an HTTPException. Only the voucher id comes from the client:
    the discount is computed here (V11). The phone claim is written before the order, so it stays with this account
    even if the order then fails (ceiling noted in ADR 0006)."""
    s = settings()
    if not s["enabled"]:
        raise not_applicable("Vouchers can't be used now")
    voucher = DAOVouchers().read(voucher_id, user_id)
    if not voucher:
        raise not_applicable("This voucher is not in your wallet")
    day = today()
    if not s["paskulitan_voucher_valid_from"] or not s["paskulitan_voucher_valid_from"] <= day <= s["paskulitan_voucher_valid_until"]:
        raise not_applicable("This voucher can't be used today")
    phone = receiver_phone or _e164((DAOUsers().get_users(user_id) or {}).get("phone"))
    if user_id == seller_info["user_id"] or (phone and phone == _e164(seller_info.get("phone"))):
        raise not_applicable("A voucher can't be used at your own store")
    # QĐ-E4: layer 1 is the phone, so an order with none (no receiver phone, no valid VN number on the profile) can't use a voucher.
    # Before the claims: nothing is written for it.
    if not phone:
        raise _error(409, "voucher_phone_required", "Add a phone number to use a voucher")
    amount = discount(voucher["value_vnd"], subtotal, delivery_fee, s["vnpay_min_amount_vnd"])
    if amount <= 0:
        raise not_applicable("This order is too small for a voucher")
    dao = DAOVouchers()
    # BM1: an account may lock at most paskulitan_voucher_count phones, checked before this one is claimed.
    # shortcut: read then claim, so N orders at once with new phones can all pass the count check (up to N over); a DB trigger if that matters.
    phones = dao.claimed_phones(voucher["campaign"], user_id)
    if phone not in phones and len(phones) >= s["paskulitan_voucher_count"]:
        raise _error(409, "voucher_phone_limit", "This account already used vouchers with too many phone numbers")
    if dao.claim_phone(voucher["campaign"], phone, user_id) != user_id:
        raise _error(409, "voucher_phone_used", "This phone number already used vouchers from another account")
    return {"voucher_id": voucher["id"], "discount_amount": amount}


def _e164(phone):
    try:
        return to_e164_vn(phone)
    except ValueError:   # none, or not a VN mobile: no phone to compare
        return None


def cancelled_voucher(order: dict) -> dict:
    """For a cancelled order that used a voucher: did the voucher come back (today <= valid_until), and until when."""
    if order.get("status") != "cancelled" or not order.get("voucher_id"):
        return {}
    until = settings()["paskulitan_voucher_valid_until"]
    return {"voucher_back": until is None or today() <= until, "voucher_valid_until": until and until.isoformat()}


@router.get("")
def wallet(user=Depends(verify_token)):
    s = settings()
    day = today()
    registration = DAOCampaignRegistrations().read(CAMPAIGN, user["id"])
    vouchers = DAOVouchers().read_wallet(user["id"])
    return {
        "enabled": s["enabled"],
        "registered": registration is not None,
        "activated": bool(registration and registration["activated_at"]),
        "valid_from": s["paskulitan_voucher_valid_from"] and s["paskulitan_voucher_valid_from"].isoformat(),
        "valid_until": s["paskulitan_voucher_valid_until"] and s["paskulitan_voucher_valid_until"].isoformat(),
        "vnpay_min_amount_vnd": s["vnpay_min_amount_vnd"],
        "vouchers": [{"id": v["id"], "value_vnd": v["value_vnd"], "state": state(v, s, day),
                      "order_id": (v["order"] or {}).get("id")} for v in vouchers],
    }


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


@router.post("/activate")
def activate(body: Schema.RequestActivateVouchers):
    """No sign-in: the token alone opens the vouchers of the account it was sent to. POST from the page, never GET,
    because mail scanners open the links in an email before the guest does (QA spec #5)."""
    s = settings()
    email = DAOVouchers().activate(hashlib.sha256(body.token.encode()).hexdigest(),
                                   s["paskulitan_voucher_count"], s["paskulitan_voucher_vnd"])
    if not email:
        raise _error(404, "invalid_token", "This link is not valid")
    return {"activated": True, "email": mask_email(email)}
