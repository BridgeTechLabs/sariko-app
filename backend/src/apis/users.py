import datetime
import uuid
import traceback
from typing import List, Optional
import json
import logging

from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    status,
    Query, 
    Response
)

import time

from core.auth import verify_token
from core.phone import to_e164_vn
from core.store_hours import VN_TZ
from dao.dao_admin_config import DAOAdminConfig
from dao.dao_users import DAOUsers
from dao.dao_seller_profiles import DAOSellerProfiles
from dao.dao_user_addresses import DAOUserAddresses
from dao.dao_push_subscriptions import DAOPushSubscriptions
from dao.dao_promo_push import DAOPromoPush
from schemas import Schema
from utils.storage import upload_image_base64

router = APIRouter(prefix="/users")
logger = logging.getLogger(__name__)

# Legal text, not a parameter: the same sentence shows under the switch (i18n promo_push.consent_text, tested
# word for word). A history row keeps the sentence it was given, so a change here leaves old rows as they were.
PROMO_PUSH_CONSENT_TEXT = {
    "en-PH": "Send me notifications about SariKo events and promotions. I can turn them off at any time in my account.",
    "vi": "Gửi cho tôi thông báo về sự kiện và khuyến mãi của SariKo. Tôi có thể tắt bất cứ lúc nào trong tài khoản.",
}


@router.get("/info/me")
def get_current_user_profile(user=Depends(verify_token)):
    try:
        dao_users = DAOUsers()
        users = dao_users.get_users(user_id=user["id"])
        if users and users.get("is_seller"):
            dao = DAOSellerProfiles()
            profile = dao.read_seller_profile_by_user_id(user["id"])
            if profile:
                users.update({"seller_id": profile["id"]})
                if profile.get("avatar_url"):
                    users["avatar_url"] = profile["avatar_url"]
                if profile.get("phone"):
                    users["phone"] = profile["phone"]

        return {"success": True , "user": users}
    
    except HTTPException as e:
        logger.exception(f"Exception in /users/me: {repr(e)}")
        if e.status_code == 401:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid JWT token - {repr(e)}",
            )
    
    except Exception as e:
        logger.exception(f"Exception in /users/me: {repr(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{repr(e)}",
        )
        
        
@router.patch("/me/profile")
def update_current_user_profile(body: Schema.RequestUpdateProfile, user=Depends(verify_token)):
    # Store E.164 so "0901…", "901…" and "+84901…" end up the same; a bad number
    # is refused here instead of surfacing at Lalamove booking time.
    if body.phone:
        try:
            body.phone = to_e164_vn(body.phone)
        except ValueError:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid phone number")

    try:
        user_id = user["id"]
        dao_users = DAOUsers()
        dao_seller = DAOSellerProfiles()
        data = body.model_dump(exclude_none=True)

        seller_profile = dao_seller.read_seller_profile_by_user_id(user_id)
        is_seller = seller_profile is not None

        if data.get("avatar_url") and is_seller:
            dao_seller.update_avatar_url(user_id, data.pop("avatar_url"))

        if is_seller:
            seller_fields = {}
            for field in ("phone", "address", "lat", "lon", "store_name", "description"):
                if field in data:
                    seller_fields[field] = data.pop(field)
            if "description" in seller_fields:
                seller_fields["description"] = seller_fields["description"] or None   # "" clears it
            data.pop("address_details", None)
            if seller_fields:
                dao_seller.update_seller_profile_info(user_id, seller_fields)
        else:
            if body.address:
                dao_addresses = DAOUserAddresses()
                dao_addresses.upsert_default_address(
                    user_id=user_id,
                    address=body.address,
                    address_details=body.address_details,
                    lat=body.lat,
                    lon=body.lon,
                    # Onboarding sends name/phone in the same request, before users is updated below
                    receiver_name=body.name,
                    phone_number=body.phone,
                )
            for field in ("address", "address_details", "lat", "lon", "description"):
                data.pop(field, None)

        updated_user = dao_users.update_user_profile(user_id, data)

        return {"success": True, "user": updated_user}

    except Exception as e:
        logger.exception(f"Exception in PATCH /users/me/profile: {repr(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{repr(e)}",
        )


@router.post("/me/avatar")
def upload_avatar(body: Schema.RequestUploadImage, user=Depends(verify_token)):
    try:
        user_id = user["id"]
        seller_profile = DAOSellerProfiles().read_seller_profile_by_user_id(user_id)
        # New path per upload: it is cached for a year, so a fixed name + ?v could keep showing the old photo
        folder = f"avatar-sellers/{seller_profile['id']}" if seller_profile else f"avatar-buyers/{user_id}"
        url = upload_image_base64(f"{folder}/avatar-{int(time.time())}.jpg", body.image_base64)
        return {"success": True, "avatar_url": url}
    except Exception as e:
        logger.exception(f"Exception in POST /users/me/avatar: {repr(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{repr(e)}",
        )


@router.get("/me/address")
def get_default_address(user=Depends(verify_token)):
    try:
        dao_addresses = DAOUserAddresses()
        address = dao_addresses.read_default_address(user["id"])
        return {"success": True, "address": address}
    except Exception as e:
        logger.exception(f"Exception in GET /users/me/address: {repr(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{repr(e)}",
        )


@router.post("/me/push-subscriptions")
def create_push_subscription(body: Schema.RequestCreatePushSubscription, user=Depends(verify_token)):
    # No DELETE: the browser unsubscribes on toggle-off / sign-out, the push
    # service then answers 410 and push_service drops the row.
    try:
        DAOPushSubscriptions().upsert_subscription(
            user_id=user["id"],
            endpoint=body.endpoint,
            p256dh=body.keys.p256dh,
            auth=body.keys.auth,
        )
        return {"success": True}
    except Exception as e:
        logger.exception(f"Exception in POST /users/me/push-subscriptions: {repr(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{repr(e)}",
        )


@router.get("/me/promo-push")
def get_promo_push(user=Depends(verify_token)):
    return {"on": DAOPromoPush().is_on(user["id"])}


@router.put("/me/promo-push")
def set_promo_push(body: Schema.RequestSetPromoPush, user=Depends(verify_token)):
    """Event / promotion push on / off (flow 20261212-admin-announcements QĐ-A2). Each change writes one consent
    history row; no change (on when on) writes nothing."""
    dao = DAOPromoPush()
    now = datetime.datetime.now(VN_TZ)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    # only turning ON is capped: taking consent back is always allowed (NĐ 13)
    limit = DAOAdminConfig().get_positive_int("promo_push_changes_per_day", 20)
    if body.on and dao.count_changes_since(user["id"], day_start) >= limit:
        raise HTTPException(status_code=429, detail={"code": "too_many_changes",
                                                     "message": "Changed too many times today"})
    if dao.switch(user["id"], body.on, now.isoformat()):
        try:
            dao.add_history(user["id"], body.on, body.locale, PROMO_PUSH_CONSENT_TEXT[body.locale], body.source)
        except Exception:
            dao.switch(user["id"], not body.on, now.isoformat())   # no change without its consent row (NĐ 13 proof)
            raise
    return {"on": body.on}


@router.get("/info/{user_id}")
def get_user_profile(user_id: str, user=Depends(verify_token)):
    pass