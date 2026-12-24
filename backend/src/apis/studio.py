"""Endpoints for the AI Studio server (post.sariko.store, docs/dev/20261123-studio-integration, ADR 0005). It sends
header X-Studio-Key = STUDIO_API_KEY, a key of its own, not the Admin Gateway's (least privilege). The key unset or
empty turns them off (503): an empty key never matches. Not in the public /docs."""
import base64
import hashlib
import hmac
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from core.auth import verify_token
from dao.dao_orders import DAOOrders
from dao.dao_seller_profiles import DAOSellerProfiles
from schemas import Schema

LOGIN_CODE_SECONDS = 60   # protocol constant, not a business parameter (QĐ-4)


def verify_studio_key(x_studio_key: str = Header(default="")):
    key = os.getenv("STUDIO_API_KEY", "")
    if not key:
        raise HTTPException(status_code=503, detail="Studio API is off")
    if not hmac.compare_digest(x_studio_key.encode(), key.encode()):
        raise HTTPException(status_code=401, detail="Invalid Studio key")


router = APIRouter(prefix="/studio", include_in_schema=False)


@router.get("/ref-stats", dependencies=[Depends(verify_studio_key)])
def ref_stats(slug: str, days: int = Query(default=30, ge=1, le=90)):
    """QĐ-2: per post (ref) of a store, how many orders it brought and their dishes' total. Counts only, no buyer data."""
    seller = DAOSellerProfiles().read_seller_by_slug_name(slug)
    if not seller:
        raise HTTPException(status_code=404, detail="Store not found")
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stats = defaultdict(lambda: {"orders": 0, "items_total": Decimal(0)})
    for order in DAOOrders().read_ref_orders(seller["id"], since):
        row = stats[(order["ref_code"], order["ref_source"])]
        row["orders"] += 1
        row["items_total"] += Decimal(str(order["subtotal"]))
    refs = [{"ref": ref, "source": source, "orders": row["orders"], "items_total": int(row["items_total"])}
            for (ref, source), row in stats.items()]
    return {"success": True, "slug": slug, "days": days, "refs": refs}


# ── One-time login code (QĐ-4): the app signs "this seller is store <slug> for 60 seconds" with STUDIO_LOGIN_SECRET,
# a key only the app has (never on Netlify: whoever holds STUDIO_API_KEY must not be able to sign codes). The seller's
# phone carries it to post.sariko.store/#code=...; the Studio server trades it at /whoami for the slug. Not stored: a
# code works again within its 60 seconds (accepted, it only lives after the # and Studio clears it at once).

def login_secret() -> bytes:
    secret = os.getenv("STUDIO_LOGIN_SECRET", "")
    if not secret:   # an empty key would let anyone sign
        raise HTTPException(status_code=503, detail="Studio login is off")
    return secret.encode()


def sign(secret: bytes, payload: str) -> bytes:
    return hmac.new(secret, payload.encode(), hashlib.sha256).hexdigest().encode()


@router.post("/login-code")
def login_code(user=Depends(verify_token)):
    secret = login_secret()
    profile = DAOSellerProfiles().read_seller_profile_by_user_id(user["id"])
    if not profile or not profile.get("is_listed"):
        raise HTTPException(status_code=403, detail="Not a listed store")
    payload = f"{profile['slug']}.{int(time.time()) + LOGIN_CODE_SECONDS}"
    code = base64.urlsafe_b64encode(payload.encode() + b"." + sign(secret, payload)).decode()
    return {"success": True, "code": code, "expires_in": LOGIN_CODE_SECONDS}


@router.post("/whoami", dependencies=[Depends(verify_studio_key)])
def whoami(body: Schema.RequestStudioWhoami):
    """The store a login code was made for. Any bad code is a 401: never say which part failed."""
    secret = login_secret()
    try:   # binascii.Error and UnicodeDecodeError are ValueErrors, so is a code without two dots
        slug, exp, sig = base64.urlsafe_b64decode(body.code).decode().rsplit(".", 2)
        valid = hmac.compare_digest(sig.encode(), sign(secret, f"{slug}.{exp}")) and int(exp) >= time.time()
    except ValueError:
        valid = False
    if not valid or not DAOSellerProfiles().is_slug_listed(slug):
        raise HTTPException(status_code=401, detail="Invalid login code")
    return {"success": True, "slug": slug}
