"""Existing sellers complete their seller profile (spec docs/dev/seller-profile-completion).

GET tells the app which groups are missing (banner on Today, dot on Me, the form shows only
those); POST saves them with the /join rules. Identity / tax / agreement go into an
onboarding_applications row (source existing_seller) linked to the seller; bank, phone and
pickup address go straight into seller_profiles, where payouts and Lalamove read them.
Personal data never goes to the logs: errors carry a code, not the values.
"""
import base64
import binascii
import logging
import uuid
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request

from apis import onboarding as join
from core.auth import verify_token
from core.phone import to_e164_vn
from core.seller_kyc import age, bank_holder_matches, id_error, mask, name_matches, squash, valid_bank_account, valid_tax_code
from core.store_hours import VN_TZ
from dao.dao_admin_config import DAOAdminConfig
from dao.dao_seller_profile_completion import DAOSellerProfileCompletion
from schemas import Schema
from services import email_service, push_service
from utils.storage import compress_to_jpeg, list_private, remove_private, upload_private

router = APIRouter(prefix="/sellers/me/profile-completion")
logger = logging.getLogger(__name__)

GROUPS = ("identity", "id_document", "tax", "bank", "phone", "pickup_address", "agreement")
IDENTITY_FIELDS = ("full_name", "date_of_birth", "nationality", "id_type", "id_number",
                   "id_expiry_date", "residential_address")
BANK_FIELDS = ("bank_name", "bank_account_number", "bank_account_holder")
DONE_STATUSES = ("submitted", "approved")
# Change requests (docs/dev/20261215-seller-kyc-edit QĐ-1b.1-1b.9): the fields of each group a request can change.
REQUEST_GROUPS = {"identity": IDENTITY_FIELDS + ("email",), "tax": ("tax_resident", "tax_code"), "bank": BANK_FIELDS}
SELLER_SIDE = BANK_FIELDS + ("tax_resident",)   # read from seller_profiles (payouts, withholding); the rest: application
PHOTO_FIELDS = ("full_name", "id_number", "id_type", "id_expiry_date")
REQUESTS_PER_DAY = "seller_kyc_edit_requests_per_day"
PHOTO_FOLDER = "kyc-change"
SETTINGS_DEFAULTS = join.SETTINGS_DEFAULTS
_error = join._error


def _settings() -> dict:
    return DAOAdminConfig().get_positive_ints(SETTINGS_DEFAULTS)


def holder_mismatch(seller: dict, app) -> bool:
    """Q12: the bank account is in someone else's name (or the ID name lacks a word, e.g. the middle name)."""
    app = app or {}
    return bool(app.get("full_name") and seller.get("bank_account_holder")
                and not bank_holder_matches(seller["bank_account_holder"], app["full_name"]))


def missing_groups(seller: dict, app, id_documents: int, agreement_version: int) -> list:
    """The one place that decides what is missing (banner, Me dot and form all use it). The admin Overview's
    "Sellers missing info" card copies this rule (sariko-admin-panel backend/src/utils/seller_completion.py): keep
    the two in sync."""
    app = app or {}
    missing = []
    if app.get("status") not in DONE_STATUSES or not all(app.get(f) for f in IDENTITY_FIELDS):
        missing.append("identity")
    if app.get("id_type") == "passport" and id_documents == 0:   # Q6: no CCCD photo for Vietnamese sellers
        missing.append("id_document")
    if app.get("tax_resident") is None:
        missing.append("tax")
    if not all(seller.get(f) for f in BANK_FIELDS) or holder_mismatch(seller, app):
        missing.append("bank")
    if not seller.get("phone"):
        missing.append("phone")
    if not seller.get("address") or seller.get("lat") is None or seller.get("lon") is None:
        missing.append("pickup_address")
    if str(app.get("agreement_version")) != str(agreement_version) or not app.get("personal_data_consent_at"):
        missing.append("agreement")
    return missing


def bank_holder_only(seller: dict, app, missing: list) -> bool:
    """QĐ-1b.6 (G1): a full bank whose holder is off, or whose owner's ID is still to fill in, opens the holder only."""
    return all(seller.get(f) for f in BANK_FIELDS) and (holder_mismatch(seller, app) or "identity" in missing)


def stored(seller: dict, app, field: str):
    return (seller if field in SELLER_SIDE else app or {}).get(field)


def needs_photo(changes: dict, app) -> bool:
    """J3 / Q6: a new name or passport needs a new passport photo; CCCD never. Same rule as the approve function."""
    return (changes.get("id_type") or (app or {}).get("id_type")) == "passport" and any(f in changes for f in PHOTO_FIELDS)


def groups_of(fields) -> list:
    return [g for g, names in REQUEST_GROUPS.items() if any(f in fields for f in names)]


def check_holder(changes: dict, seller: dict, app) -> None:
    """L116: the name and the holder must still match with the new values in (old + new)."""
    if not ({"full_name", *BANK_FIELDS} & set(changes)):
        return
    name = changes.get("full_name") or (app or {}).get("full_name")
    holder = changes.get("bank_account_holder") or seller.get("bank_account_holder")
    if name and holder and not bank_holder_matches(holder, name):
        raise _error(400, "bank_holder_mismatch", "The bank account must be in your own name", field="bank_account_holder")


def check_change(changes: dict, seller: dict, app, settings) -> None:
    """1B-20: before approving, the final values (stored + changes) get the form's checks again, with today's date
    and settings (a passport can have run short since it was sent)."""
    final = {f: stored(seller, app, f) for names in REQUEST_GROUPS.values() for f in names}
    final.update(changes)
    groups = groups_of(changes)
    text = {f: v or "" for f, v in final.items()}
    body = Schema.RequestKycChangeRequest(
        identity={**{f: text[f] for f in ("full_name", "nationality", "id_type", "residential_address", "id_number", "email")},
                  "date_of_birth": final["date_of_birth"], "id_expiry_date": final["id_expiry_date"]}
        if "identity" in groups else None,
        tax={"tax_resident": final["tax_resident"], "tax_code": final["tax_code"]} if "tax" in groups else None,
        bank={f: text[f] for f in BANK_FIELDS} if "bank" in groups else None,
    )
    check_kyc(body, app, seller, settings)
    check_holder(changes, seller, app)


def request_view(req, app):
    """The seller's own request: field names, new values with ID / account numbers masked, no photo paths."""
    changes = req["changes"]
    return {
        "id": req["id"], "status": req["status"], "fields": list(changes),
        "new": {f: mask(v) if f in ("id_number", "bank_account_number") else v for f, v in changes.items()},
        "photo_count": len(req["files"]), "photo_required": needs_photo(changes, app),
        "reason": req["reason"], "created_at": req["created_at"], "decided_at": req["decided_at"],
    }


def _db(what: str, call, *args):
    """BM-1b2: a DB error can quote the row (ID / account numbers): log its type only."""
    try:
        return call(*args)
    except Exception as e:
        logger.error(f"[KycChange] {what} failed: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Could not save, please try again")


def request_photos(seller_id: str, request_id: str) -> list:
    """Every object of the request in the bucket, the ones a parallel upload left out of files too."""
    return list_private(join.BUCKET, f"{PHOTO_FOLDER}/{seller_id}", f"{request_id}-")


def remove_request_photos(seller_id: str, request_id: str, keep=()) -> None:
    """After a cancel / reject / approve: the objects go (Decree 13); an error is logged, never raised (outside the
    transaction, runs again fine)."""
    try:
        paths = [p for p in request_photos(seller_id, request_id) if p not in keep]
    except Exception as e:
        logger.error(f"[KycChange] request={request_id} photos not listed: {type(e).__name__}")
        return
    remove_photos(paths, request_id)


def remove_photos(paths, request_id: str) -> None:
    for path in paths:
        try:
            remove_private(join.BUCKET, path)
        except Exception as e:
            logger.error(f"[KycChange] request={request_id} photo not removed: {type(e).__name__}")


def send_bank_email(background: BackgroundTasks, dao, seller: dict, changes: dict, approved: bool) -> None:
    """QĐ-1b.13 (J4): to the LOGIN email (the application email is one of the fields a request changes), after the
    response; DEV goes to the support inbox. Last 4 digits only, never the bank name: the sender types it, and this
    email is the warning to the real owner (BM-1b3)."""
    if not email_service.configured() or not set(BANK_FIELDS) & set(changes):
        return
    number = changes.get("bank_account_number") or seller.get("bank_account_number") or ""
    word = "approved" if approved else "received"
    text = (f"Hello,\n\nYour payout bank account change was {word}. New account ending {number[-4:]}.\n\n"
            "If this was not you, reply to this email right away.\n\nSariko")

    def send():   # after the write: a failed read or send never fails the request
        try:
            login = dao.read_user_email(seller["user_id"])
            if login:
                to, subject = email_service.seller_recipient(login, f"Your Sariko payout account change was {word}")
                email_service.send(to, subject, text, email_service.support_inbox())
        except Exception as e:   # error type only: never the address or the body
            logger.error(f"[KycChange] seller={seller['id']} bank email not sent: {type(e).__name__}")
    background.add_task(send)


def _load(user):
    dao = DAOSellerProfileCompletion()
    seller = dao.read_seller(user["id"])
    if not seller:
        raise HTTPException(status_code=403, detail="User is not a seller")
    app = dao.read_application(seller["id"])
    id_documents = dao.count_id_documents(app["id"]) if app else 0
    return dao, seller, app, id_documents


def limits(settings) -> dict:
    return {
        "min_age": settings["onboarding_min_age"],
        "min_id_validity_months": settings["onboarding_min_id_validity_months"],
        "max_file_mb": settings["onboarding_max_file_mb"],
        "max_files_per_kind": settings["onboarding_max_files_per_kind"],
    }


def _state(dao, user, seller, app, id_documents, settings) -> dict:
    app = app or {}
    missing = missing_groups(seller, app, id_documents, settings["seller_agreement_version"])
    latest = dao.latest_change_request(seller["id"])
    return {
        "success": True,
        "complete": not missing,
        "missing": missing,
        "agreement_version_current": settings["seller_agreement_version"],
        # The form then shows the full name next to the bank account, so a missing middle name can be fixed.
        "name_mismatch": holder_mismatch(seller, app),
        "bank_holder_only": bank_holder_only(seller, app, missing),
        # The pending request, or the last one if it was rejected (its reason shows until a new one is sent).
        "change_request": request_view(latest, app) if latest and latest["status"] in ("pending", "rejected") else None,
        "limits": limits(settings),
        "id_document_files": id_documents,
        # Owner-only. ID and account numbers come back masked; an empty field on save keeps them.
        "prefill": {
            "full_name": app.get("full_name") or "",
            "date_of_birth": app.get("date_of_birth"),
            "nationality": app.get("nationality") or "",
            "id_type": app.get("id_type") or "",
            "id_number_masked": mask(app.get("id_number")),
            "id_expiry_date": app.get("id_expiry_date"),
            "residential_address": app.get("residential_address") or "",
            "email": app.get("email") or dao.read_user_email(user["id"]) or "",
            "tax_resident": app.get("tax_resident"),
            "tax_code": app.get("tax_code") or "",
            "bank_name": seller.get("bank_name") or "",
            "bank_account_number_masked": mask(seller.get("bank_account_number")),
            "bank_account_holder": seller.get("bank_account_holder") or "",
            "phone": seller.get("phone") or "",
            "address": seller.get("address") or "",
            "lat": seller.get("lat"),
            "lon": seller.get("lon"),
        },
    }


@router.get("")
def get_profile_completion(user=Depends(verify_token)):
    dao, seller, app, id_documents = _load(user)
    return _state(dao, user, seller, app, id_documents, _settings())


def _new_value(value) -> str:
    """A typed ID / account number; empty or the masked one sent back = keep the stored one."""
    value = squash(value or "")
    return "" if "•" in value else value


def _required(value, field):
    if not squash(value or ""):
        raise _error(400, "missing_field", "Required field is empty", field=field)
    return squash(value)


def check_kyc(body, app, seller, settings) -> tuple:
    """Checks the identity / tax / bank groups of body and returns (application fields, seller_profiles fields) to
    write. Shared by the seller's form and the admin gateway (docs/dev/20261124-seller-kyc-admin QĐ-1)."""
    app_data, seller_data = {}, {}
    today = date.today()
    if body.identity:
        i = body.identity
        id_number = _new_value(i.id_number) or (app or {}).get("id_number") or ""
        app_data.update(
            full_name=join.full_name(i.full_name, i.first_name, i.last_name),
            nationality=_required(i.nationality, "nationality"),
            residential_address=_required(i.residential_address, "residential_address"),
            id_type=i.id_type,
            id_number=id_number,
        )
        if i.date_of_birth is None:
            raise _error(400, "missing_field", "Required field is empty", field="date_of_birth")
        if age(i.date_of_birth, today) < settings["onboarding_min_age"]:
            raise _error(400, "under_age", "Seller is under the minimum age", min_age=settings["onboarding_min_age"])
        code = id_error(i.id_type, id_number, i.id_expiry_date, today, settings["onboarding_min_id_validity_months"])
        if code:
            raise _error(400, code, "Check the ID document", months=settings["onboarding_min_id_validity_months"])
        email = (i.email or "").strip()
        if email and not join.EMAIL_RE.match(email):
            raise _error(400, "invalid_email", "Invalid email")
        app_data.update(date_of_birth=i.date_of_birth.isoformat(), id_expiry_date=i.id_expiry_date.isoformat())
        if email:
            app_data["email"] = email
    if getattr(body, "full_name", None) is not None:   # the seller form's name fix (not in the admin body)
        app_data["full_name"] = join.full_name(body.full_name)
    if body.tax:
        if body.tax.tax_resident is None:
            raise _error(400, "missing_field", "Required field is empty", field="tax_resident")
        if not squash(body.tax.tax_code or ""):
            raise _error(400, "missing_field", "Required field is empty", field="tax_code")
        if not valid_tax_code(body.tax.tax_code):
            raise _error(400, "invalid_tax_code", "Tax code must be 10 or 13 digits")
        app_data.update(tax_resident=body.tax.tax_resident, tax_code=squash(body.tax.tax_code or "") or None)
        seller_data["tax_resident"] = body.tax.tax_resident  # the withholding rate reads it here
    if body.bank:
        number = _new_value(body.bank.bank_account_number).replace(" ", "") or seller.get("bank_account_number") or ""
        if not valid_bank_account(number):
            raise _error(400, "invalid_bank_account", "Account number must be 6 to 20 digits")
        seller_data.update(
            bank_name=_required(body.bank.bank_name, "bank_name"),
            bank_account_number=number,
            bank_account_holder=_required(body.bank.bank_account_holder, "bank_account_holder"),
        )
    return app_data, seller_data


@router.post("")
def save_profile_completion(body: Schema.RequestSellerProfileCompletion, request: Request, user=Depends(verify_token)):
    settings = _settings()
    dao, seller, app, id_documents = _load(user)
    version = settings["seller_agreement_version"]

    # Locked rows: a group that is already complete is not rewritten here; its changes go through a change request
    # (POST /change-request). Checked first, so a locked request tells nothing about its data.
    open_groups = missing_groups(seller, app, id_documents, version)
    holder_only = bank_holder_only(seller, app, open_groups)
    locked = [g for g in GROUPS if g != "id_document" and getattr(body, g, None) is not None and g not in open_groups
              and not (g == "bank" and holder_only)]
    if body.full_name is not None and "identity" not in open_groups and "identity" not in locked:
        locked.insert(0, "identity")   # a name change goes through a change request (QĐ-1b.2)
    if locked:
        raise _error(409, "group_locked", "This section is already complete", groups=locked)
    if body.bank and holder_only:
        # QĐ-1b.6: only the holder; the account number and bank change through a request once the names match.
        number = _new_value(body.bank.bank_account_number).replace(" ", "")
        if squash(body.bank.bank_name).casefold() != squash(seller["bank_name"]).casefold():
            raise _error(409, "bank_holder_only", "Only the account holder can be changed now", field="bank_name")
        if number and number != seller["bank_account_number"]:
            raise _error(409, "bank_holder_only", "Only the account holder can be changed now", field="bank_account_number")

    # The form sends every missing group at once (id_document is a separate upload), so an
    # application row is never created half-filled.
    sent = {g for g in GROUPS if getattr(body, g, None) is not None}
    lacking = [g for g in missing_groups(seller, app, id_documents, version) if g != "id_document" and g not in sent]
    if lacking:
        raise _error(400, "missing_group", "Fill in every missing section", groups=lacking)
    if not sent and body.full_name is None:
        raise _error(400, "nothing_to_save", "Nothing to save")

    # 1. Check everything before writing anything.
    app_data, seller_data = check_kyc(body, app, seller, settings)
    if body.bank and holder_only:
        seller_data["bank_name"] = seller["bank_name"]   # as stored, not as typed (no history row for a case change)
    if body.phone is not None:
        try:
            seller_data["phone"] = to_e164_vn(body.phone)
        except ValueError:
            raise _error(400, "invalid_phone", "Invalid phone number")
    if body.pickup_address:
        p = body.pickup_address
        if p.lat is None or p.lon is None or not (-90 <= p.lat <= 90 and -180 <= p.lon <= 180):
            raise _error(400, "invalid_location", "Pick the pickup address on the map")
        seller_data.update(address=_required(p.address, "address"), lat=p.lat, lon=p.lon)

    name = app_data.get("full_name") or (app or {}).get("full_name") or ""
    if body.agreement:
        a = body.agreement
        if not a.agreed:
            raise _error(400, "agreement_required", "Please accept the Seller Agreement")
        if not a.personal_data_consent:
            raise _error(400, "consent_required", "Please accept the processing of your personal data")
        if a.agreement_version != version:
            raise _error(409, "agreement_outdated", "The Seller Agreement was updated, please reload the page")
        if not name_matches(a.signature_name, name):
            raise _error(400, "signature_mismatch", "Type your full name exactly as above")
        now = datetime.now(timezone.utc).isoformat()
        app_data.update(agreement_version=str(version), agreed_at=now, personal_data_consent_at=now,
                        signature_name=squash(a.signature_name),
                        ip=join._client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:500])
    holder = seller_data.get("bank_account_holder") or seller.get("bank_account_holder")
    if (body.bank or "full_name" in app_data) and name and holder and not bank_holder_matches(holder, name):
        raise _error(400, "bank_holder_mismatch", "The bank account must be in your own name")

    # 2. Write: the application row first (it has the constraints), then seller_profiles.
    final = {**seller, **seller_data}
    snapshot = {"phone": final["phone"], "pickup_address": final["address"],
                **{f: final[f] for f in BANK_FIELDS}}
    try:
        if app:
            update = {**app_data, **snapshot}
            if "full_name" in app_data and app["status"] != "submitted":
                # Q13: changed identity goes back to review (also after needs_info / rejected)
                update.update(status="submitted", submitted_at=datetime.now(timezone.utc).isoformat())
            dao.update_application(app["id"], update)
        elif app_data:
            dao.create_application({
                **app_data, **snapshot,
                "source": "existing_seller",
                "seller_profile_id": seller["id"],
                "status": "submitted",
                "submitted_at": datetime.now(timezone.utc).isoformat(),
                "email": app_data.get("email") or dao.read_user_email(user["id"]) or "",
                "store_name": seller.get("store_name") or "",
                "tier": seller["tier"],
                "menu": [],
            })
        if seller_data:
            dao.update_seller(seller["id"], seller_data)
    except Exception as e:
        # The DB error text can quote the row (ID number, account): log the type only.
        logger.error(f"[ProfileCompletion] save failed for seller {seller['id']}: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Could not save, please try again")

    dao, seller, app, id_documents = _load(user)
    return _state(dao, user, seller, app, id_documents, settings)


def read_photo(file_base64: str, settings) -> tuple:
    """(content, content_type, ext) of a passport photo: size, type, a JPEG re-encode; 400 with a code otherwise."""
    data = file_base64.split(",", 1)[1] if file_base64.startswith("data:") else file_base64
    try:
        content = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise _error(400, "invalid_file", "Could not read the file")
    max_mb = settings["onboarding_max_file_mb"]
    if len(content) > max_mb * 1024 * 1024:
        raise _error(400, "file_too_large", "File is too large", mb=max_mb)
    content_type, ext = join._sniff(content)
    if content_type is None:
        raise _error(400, "invalid_file_type", "Use a JPG, PNG or PDF file")
    if ext != "pdf":
        content, content_type, ext = compress_to_jpeg(content), "image/jpeg", "jpg"
    return content, content_type, ext


def store_id_document(dao, app, id_documents: int, body, settings) -> dict:
    """Checks and stores one passport photo of the application; returns the onboarding_files row. Shared by the
    seller's form and the admin gateway."""
    if body.kind != "id_document":
        raise _error(400, "invalid_file_kind", "Invalid document type")
    if not app:
        raise _error(409, "identity_required", "Save your identity first")
    if app.get("id_type") != "passport":
        raise _error(400, "id_document_not_needed", "Only a passport photo is needed")
    limit = settings["onboarding_max_files_per_kind"]
    if id_documents >= limit:
        raise _error(400, "too_many_files", "Too many files of this type", limit=limit)

    content, content_type, ext = read_photo(body.file_base64, settings)
    path = f"{app['id']}/id_document-{uuid.uuid4()}.{ext}"
    upload_private(join.BUCKET, path, content, content_type)
    return dao.create_file({"application_id": app["id"], "kind": "id_document", "item_key": None,
                            "storage_path": path, "content_type": content_type, "size_bytes": len(content)})


@router.post("/files")
def upload_id_document(body: Schema.RequestUploadOnboardingFile, user=Depends(verify_token)):
    """Passport photo of a foreign seller. Vietnamese sellers give the ID number only (Q6)."""
    settings = _settings()
    dao, seller, app, id_documents = _load(user)
    if not {"id_document", "identity"} & set(missing_groups(seller, app, id_documents, settings["seller_agreement_version"])):
        raise _error(409, "group_locked", "This section is already complete", groups=["id_document"])
    store_id_document(dao, app, id_documents, body, settings)
    dao, seller, app, id_documents = _load(user)
    return _state(dao, user, seller, app, id_documents, settings)


# ── Change requests (docs/dev/20261215-seller-kyc-edit QĐ-1b.8): a complete ID / tax / bank group changes only after
# an admin approves (Admin Gateway approve -> admin_apply_kyc_change_request). Logs carry ids and field names only.

def _photo_entry(seller_id: str, request_id: str, file_base64: str, settings) -> dict:
    content, content_type, ext = read_photo(file_base64, settings)
    path = f"{PHOTO_FOLDER}/{seller_id}/{request_id}-{uuid.uuid4()}.{ext}"
    upload_private(join.BUCKET, path, content, content_type)
    return {"storage_path": path, "content_type": content_type, "size_bytes": len(content)}


@router.post("/change-request", status_code=201)
def send_change_request(body: Schema.RequestKycChangeRequest, background: BackgroundTasks, user=Depends(verify_token)):
    settings = _settings()
    dao, seller, app, id_documents = _load(user)
    sent = [g for g in REQUEST_GROUPS if getattr(body, g) is not None]
    if not sent:
        raise _error(400, "nothing_to_save", "Nothing to save")
    # A missing group is saved on the form; without a complete identity there is no name to check the holder against.
    missing = missing_groups(seller, app, id_documents, settings["seller_agreement_version"])
    still_open = [g for g in REQUEST_GROUPS if g in missing and (g in sent or g == "identity")]
    if still_open:
        raise _error(409, "group_open", "Fill in the missing section first", groups=still_open)
    limit = DAOAdminConfig().get_positive_int(REQUESTS_PER_DAY, 3)
    since = datetime.combine(datetime.now(VN_TZ).date(), time(), VN_TZ).isoformat()
    if _db("count", dao.count_change_requests_since, seller["id"], since) >= limit:
        raise _error(429, "too_many_requests", "Too many change requests today", limit=limit)
    if _db("read", dao.latest_change_request, seller["id"], "pending"):
        raise _error(409, "request_pending", "A change request is already waiting")

    app_data, seller_data = check_kyc(body, app, seller, settings)
    changes = {}
    for f, value in {**app_data, **seller_data}.items():
        now = stored(seller, app, f)
        if value != (now or None if f == "tax_code" else now):   # tax_code "" = none
            changes[f] = value
    if not changes:
        raise _error(400, "nothing_to_save", "Nothing to save")
    check_holder(changes, seller, app)
    photo = needs_photo(changes, app)
    if photo and not body.file_base64:
        raise _error(400, "id_document_required", "A new passport photo is needed", field="file_base64")
    if not photo and body.file_base64:
        raise _error(400, "id_document_not_needed", "Only a passport photo is needed")

    request_id = str(uuid.uuid4())
    files = [_photo_entry(seller["id"], request_id, body.file_base64, settings)] if photo else []
    pair = {"full_name", "bank_account_holder"} if {"full_name", "bank_account_holder"} & set(changes) else set()
    try:
        dao.create_change_request({"id": request_id, "seller_id": seller["id"], "changes": changes,
                                   "old_values": {f: stored(seller, app, f) for f in set(changes) | pair},
                                   "files": files})
    except Exception as e:
        remove_photos([f["storage_path"] for f in files], request_id)
        if getattr(e, "code", None) == "23505":   # the one-pending index: a second tab got there first
            raise _error(409, "request_pending", "A change request is already waiting")
        logger.error(f"[KycChange] seller={seller['id']} request={request_id} not saved: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Could not save, please try again")
    logger.warning(f"[KycChange] seller={seller['id']} request={request_id} sent fields={sorted(changes)}")

    push_service.notify_admins("admin_kyc_change_request", f"/seller-change-requests?open={request_id}",
                               store=seller.get("store_name") or "", groups=groups_of(changes))
    send_bank_email(background, dao, seller, changes, approved=False)
    return _state(dao, user, seller, app, id_documents, settings)


@router.post("/change-request/files")
def upload_change_request_photo(body: Schema.RequestUploadOnboardingFile, user=Depends(verify_token)):
    """The second passport photo of a waiting request (one request body carries one photo under nginx's 10 MB)."""
    settings = _settings()
    dao, seller, app, id_documents = _load(user)
    if body.kind != "id_document":
        raise _error(400, "invalid_file_kind", "Invalid document type")
    req = _db("read", dao.latest_change_request, seller["id"], "pending")
    if not req or not needs_photo(req["changes"], app):
        raise _error(409, "no_pending_request", "No change request is waiting for a photo")
    limit = settings["onboarding_max_files_per_kind"]
    # Counted in the bucket, not in files: objects a parallel upload left out still count (BM G1). A burst of
    # parallel uploads all pass this; later ones do not.
    if len(request_photos(seller["id"], req["id"])) >= limit:
        raise _error(400, "too_many_files", "Too many files of this type", limit=limit)
    entry = _photo_entry(seller["id"], req["id"], body.file_base64, settings)
    # ponytail: read then write files; two uploads at once can drop one row (the seller sees the count and uploads
    # again; its object goes with the request's prefix on approve / reject / cancel).
    try:
        saved = dao.update_change_request_files(req["id"], req["files"] + [entry])
    except Exception as e:
        remove_photos([entry["storage_path"]], req["id"])
        logger.error(f"[KycChange] request={req['id']} photo not saved: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Could not save, please try again")
    if not saved:   # cancelled / decided meanwhile
        remove_photos([entry["storage_path"]], req["id"])
        raise _error(409, "not_pending", "The request was already handled")
    return _state(dao, user, seller, app, id_documents, settings)


@router.delete("/change-request/{request_id}")
def cancel_change_request(request_id: uuid.UUID, user=Depends(verify_token)):
    settings = _settings()
    dao, seller, app, id_documents = _load(user)
    request_id = str(request_id)
    if not _db("cancel", dao.cancel_change_request, request_id, seller["id"]):
        req = _db("read", dao.read_change_request, request_id)
        if req and req["seller_id"] == seller["id"]:
            raise _error(409, "not_pending", "The request was already handled")
        raise HTTPException(status_code=404, detail="Change request not found")   # another store's: same as none
    remove_request_photos(seller["id"], request_id)
    logger.warning(f"[KycChange] seller={seller['id']} request={request_id} cancelled")
    return _state(dao, user, seller, app, id_documents, settings)
