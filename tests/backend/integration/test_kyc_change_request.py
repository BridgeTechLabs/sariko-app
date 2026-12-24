"""Seller change requests for a complete ID / tax / bank group (docs/dev/20261215-seller-kyc-edit, wave 1b-1,
TC ids in test names): POST / DELETE /sellers/me/profile-completion/change-request (+ /files) and the Admin Gateway
queue, approve, reject. The approve function itself is tested in tests/sql/g26_kyc_change_requests.sql; here it is
faked. DAO, storage, push, email and auth are faked. No DB, no network.
"""
import copy
import logging
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apis import admin_gateway as gw, seller_profile_completion as spc
from services import email_service, push_service
import test_seller_profile_completion as base
from test_seller_profile_completion import DB, P, SELLER_A, FakeConfig, FakeDAO, body, client, fake, jpg  # noqa: F401 (fake is autouse)

C = P + "/change-request"
KEY = "gw_test_key_0123456789"
GW = "/rest/v1/admin-gateway"
OTHER_ID = "33333333-3333-4333-8333-333333333333"
REAL_NOTIFY_ADMINS = push_service.notify_admins


class Recorder:
    def __init__(self):
        self.admins, self.sellers, self.emails, self.objects, self.removed = [], [], [], set(), []
        self.remove_fails = set()
        self.apply = {"result": "ok", "removed_paths": []}


rec = Recorder()


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    global rec
    rec = Recorder()
    DB.payouts = []
    monkeypatch.setenv("ADMIN_GATEWAY_API_KEY", KEY)
    monkeypatch.setattr(gw, "DAOSellerProfileCompletion", GwDAO)
    monkeypatch.setattr(spc, "DAOSellerProfileCompletion", GwDAO)
    monkeypatch.setattr(gw.spc, "_settings", lambda: FakeConfig().get_positive_ints(spc.SETTINGS_DEFAULTS))
    monkeypatch.setattr(spc, "upload_private", lambda bucket, path, *a: rec.objects.add(path))
    monkeypatch.setattr(spc, "list_private", lambda bucket, folder, prefix: sorted(
        p for p in rec.objects if p.startswith(f"{folder}/{prefix}")))
    monkeypatch.setattr(spc, "remove_private", remove)
    monkeypatch.setattr(gw, "signed_url", lambda bucket, path, seconds: f"https://signed/{path}")
    monkeypatch.setattr(push_service, "notify_admins", lambda event, url, **f: rec.admins.append((event, url, f)))
    monkeypatch.setattr(push_service, "notify_seller_kyc_change", lambda uid, approved: rec.sellers.append((uid, approved)))
    monkeypatch.setattr(email_service, "configured", lambda: True)
    monkeypatch.setattr(email_service, "send", lambda to, subject, text, reply_to=None: rec.emails.append((to, subject, text)))


def remove(bucket, path):
    rec.removed.append(path)
    if path in rec.remove_fails:
        raise RuntimeError("storage down")
    rec.objects.discard(path)


class GwDAO(FakeDAO):
    def apply_change_request(self, request_id, decided_by):
        if rec.apply["result"] == "ok":
            self._decide(request_id, {"status": "approved", "decided_by": decided_by, "decided_at": "now"})
        return copy.deepcopy(rec.apply)

    def list_change_requests(self, status):
        rows = [r for r in reversed(DB.requests) if status is None or r["status"] == status][:100]
        return [{**copy.deepcopy(r), "seller_profiles": {"store_name": DB.sellers[r["seller_id"]]["store_name"]}} for r in rows]

    def count_payouts(self, seller_id, status):
        return sum(p == (seller_id, status) for p in DB.payouts)


def make_complete(**kw):
    base.make_complete(**{"tax_code": body()["tax"].get("tax_code"), **kw})   # stored = what body() sends
    DB.sellers[SELLER_A]["tax_resident"] = True   # seller_profiles has it too (the payouts read it there)


def gw_client():
    app = FastAPI()
    app.include_router(gw.router, prefix="/rest/v1")
    return TestClient(app)


def send(b, user="user-a"):
    return client(user).post(C, json=b)


def bank(**kw):
    return {"bank": {**body()["bank"], **kw}}


def identity(**kw):
    return {"identity": {**body()["identity"], **kw}}


def code(r):
    return r.json()["detail"]["code"]


def pending():
    return [r for r in DB.requests if r["status"] == "pending"]


def passport_seller(photos=1):
    make_complete(id_type="passport", id_number="P1234567", nationality="Philippines")
    DB.files += [{"application_id": f"app-{SELLER_A}", "kind": "id_document", "storage_path": f"app/{n}.jpg",
                  "content_type": "image/jpeg"} for n in range(photos)]


def passport(**kw):
    return identity(**{"id_type": "passport", "id_number": "P1234567", "nationality": "Philippines", **kw})


# A. Sending (QĐ-1b.8)
def test_tc_1b_1_bank_change_waits_for_review():
    make_complete()
    before = (copy.deepcopy(DB.sellers), copy.deepcopy(DB.apps))
    r = send(bank(bank_account_number="9876543210"))
    assert r.status_code == 201, r.text
    assert (DB.sellers, DB.apps) == before   # payouts keep the old account until approved
    state = client().get(P).json()
    assert state["prefill"]["bank_account_number_masked"] == "•••• 6789"
    req = state["change_request"]
    assert req["status"] == "pending" and req["fields"] == ["bank_account_number"]
    assert req["new"] == {"bank_account_number": "•••• 3210"} and "9876543210" not in str(state)
    assert req["photo_count"] == 0 and req["photo_required"] is False
    assert state["limits"]["review_days"] == 2   # the form's "usually done in n working days"
    assert pending()[0]["old_values"] == {"bank_account_number": "0123456789"}


def test_tc_1b_2_missing_agreement_saves_and_the_bank_change_waits():
    make_complete(agreement_version="20200101")
    assert client().get(P).json()["missing"] == ["agreement"]
    assert client().post(P, json={"agreement": body()["agreement"]}).status_code == 200
    assert send(bank(bank_account_number="9876543210")).status_code == 201
    assert len(pending()) == 1


def test_tc_1b_3_same_values_with_masked_numbers_is_nothing_to_save():
    make_complete()
    b = {**identity(id_number="•••• 1234"), "tax": body()["tax"], **bank(bank_account_number="•••• 6789")}
    r = send(b)
    assert r.status_code == 400 and code(r) == "nothing_to_save"
    assert DB.requests == []


def test_tc_1b_4_unknown_keys_are_ignored():
    make_complete()
    r = send({**bank(bank_account_number="9876543210"), "tier": "enterprise", "tax_category": "goods",
              "is_verified": True, "commission_rate_override": 0})
    assert r.status_code == 201, r.text
    assert set(pending()[0]["changes"]) == {"bank_account_number"}


def test_tc_1b_5_passport_photo_rule():
    passport_seller()
    r = send(passport(id_number="P7654321"))
    assert r.status_code == 400 and code(r) == "id_document_required"
    r = send({"tax": {"tax_resident": True, "tax_code": "0123456789"}, "file_base64": jpg()})
    assert r.status_code == 400 and code(r) == "id_document_not_needed"
    assert DB.requests == [] and rec.objects == set()


def test_tc_1b_5_cccd_needs_no_photo():
    make_complete()
    r = send({**identity(residential_address="9 Nguyen Hue"), "file_base64": jpg()})
    assert r.status_code == 400 and code(r) == "id_document_not_needed"
    assert DB.requests == [] and rec.objects == set()
    r = send(identity(id_number="079090009999"))
    assert r.status_code == 201 and pending()[0]["files"] == []


def test_tc_1b_6_second_photo_then_too_many():
    passport_seller(photos=2)   # the application's own 2 photos do not count (RA ĐỀ 15)
    r = send({**passport(id_number="P7654321"), "file_base64": jpg()})
    assert r.status_code == 201, r.text
    rid = pending()[0]["id"]
    assert client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()}).status_code == 200
    files = pending()[0]["files"]
    assert len(files) == 2 and all(f["storage_path"].startswith(f"kyc-change/{SELLER_A}/{rid}-") for f in files)
    assert files[0]["content_type"] == "image/jpeg" and files[0]["size_bytes"] > 0
    r = client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()})
    assert r.status_code == 400 and code(r) == "too_many_files"
    assert client().get(P).json()["change_request"]["photo_count"] == 2


def test_tc_1b_8_pending_request_refuses_before_upload_and_a_failed_insert_removes_the_photo(monkeypatch):
    passport_seller()
    assert send({**passport(id_number="P7654321"), "file_base64": jpg()}).status_code == 201
    uploaded = set(rec.objects)
    r = send({**passport(id_number="P1111111"), "file_base64": jpg()})
    assert r.status_code == 409 and code(r) == "request_pending" and rec.objects == uploaded
    DB.requests.clear()
    rec.objects.clear()

    def broken(self, data):
        raise RuntimeError("network")
    monkeypatch.setattr(GwDAO, "create_change_request", broken)
    r = send({**passport(id_number="P7654321"), "file_base64": jpg()})
    assert r.status_code == 500 and rec.objects == set() and len(rec.removed) == 1


def test_tc_1b_9_daily_cap_counts_cancelled_requests():
    make_complete()
    FakeConfig.raw[spc.REQUESTS_PER_DAY] = limit = 2   # read from the setting, the default is not pinned (L117)
    yesterday = (datetime.now(spc.VN_TZ) - timedelta(days=1)).replace(hour=23, minute=59).isoformat()
    DB.requests.append({"id": "old", "seller_id": SELLER_A, "status": "cancelled", "changes": {}, "files": [],
                        "created_at": yesterday})
    for n in range(limit):
        assert send(bank(bank_account_number=f"98765432{n}0")).status_code == 201
        assert client().delete(f"{C}/{pending()[0]['id']}").status_code == 200
    admins, rows = len(rec.admins), len(DB.requests)
    r = send({**bank(bank_account_number="9876543299")})
    assert r.status_code == 429 and code(r) == "too_many_requests" and r.json()["detail"]["limit"] == limit
    assert len(DB.requests) == rows and len(rec.admins) == admins


def test_tc_1b_10_two_tabs_one_request(monkeypatch):
    make_complete()
    assert send(bank(bank_account_number="9876543210")).status_code == 201
    r = send(bank(bank_account_number="9876543211"))
    assert r.status_code == 409 and code(r) == "request_pending"
    # both read "no pending" at the same time: the unique index answers 23505 -> the same 409
    real = GwDAO.latest_change_request
    monkeypatch.setattr(GwDAO, "latest_change_request", lambda self, sid, status=None: None if status else real(self, sid))
    r = send(bank(bank_account_number="9876543211"))
    assert r.status_code == 409 and code(r) == "request_pending" and len(DB.requests) == 1


def test_tc_1b_11_name_and_holder_are_not_compared():
    # QĐ-1b.48: the admin compares them when approving; old_values still carry the pair (QĐ-1b.15)
    make_complete()
    r = send(identity(full_name="Trần Thị Bình"))
    assert r.status_code == 201, r.text
    assert pending()[0]["old_values"] == {"full_name": "Nguyễn Văn An", "bank_account_holder": "NGUYEN VAN AN"}
    assert gw_post(f"{pending()[0]['id']}/approve", decided_by="ops@x").status_code == 200   # nor at approval
    DB.requests.clear()
    r = send(bank(bank_account_holder="AN VAN NGUYEN"))   # holder only: the name goes into old_values too (L116)
    assert r.status_code == 201
    assert pending()[0]["old_values"] == {"bank_account_holder": "NGUYEN VAN AN", "full_name": "Nguyễn Văn An"}
    DB.requests.clear()
    r = send({**identity(full_name="Trần Thị Bình"), **bank(bank_account_holder="TRAN THI BINH")})
    assert r.status_code == 201
    assert pending()[0]["changes"] == {"full_name": "Trần Thị Bình", "bank_account_holder": "TRAN THI BINH"}


def test_tc_1b_47_form_body_new_name_with_its_holder():
    """The edit form sends the ID card + the holder from the same card: numbers left empty keep the saved ones."""
    make_complete()
    r = send({**identity(full_name="Trần Thị Bình", id_number=""), **bank(bank_account_number="", bank_account_holder="TRAN THI BINH")})
    assert r.status_code == 201, r.text
    assert pending()[0]["changes"] == {"full_name": "Trần Thị Bình", "bank_account_holder": "TRAN THI BINH"}


def test_tc_1b_47_off_holder_new_name_alone():
    """Name off the holder: the ID card alone is sent (QĐ-1b.48); an email shown from the login, unchanged, goes as ""
    so it is no change."""
    make_complete(full_name="An Nguyễn", status="approved", email=None)
    assert client().get(P).json()["prefill"]["email"] == "login-a@x.vn"
    r = send(identity(full_name="Nguyễn Văn An", id_number="", email=""))
    assert r.status_code == 201, r.text
    assert pending()[0]["changes"] == {"full_name": "Nguyễn Văn An"}


def test_tc_1b_48_name_and_holder_both_off_one_request():
    """QĐ-1b.48 / 49: the ID name and the holder both off. Nothing is missing; one Save sends both for review."""
    make_complete(full_name="An Nguyễn", status="approved")
    DB.sellers[SELLER_A]["bank_account_holder"] = "NGUYEN VAN A"
    assert client().get(P).json()["missing"] == []
    r = send({**identity(full_name="Nguyễn Văn An", id_number="", email=""),
              **bank(bank_account_number="", bank_account_holder="NGUYEN VAN AN")})
    assert r.status_code == 201, r.text
    assert pending()[0]["changes"] == {"full_name": "Nguyễn Văn An", "bank_account_holder": "NGUYEN VAN AN"}


def test_tc_1b_12_old_client_first_and_last_name():
    make_complete()
    ident = {k: v for k, v in body()["identity"].items() if k != "full_name"}
    r = send({"identity": {**ident, "first_name": "Bình", "last_name": "Trần Thị"},
              **bank(bank_account_holder="TRAN THI BINH")})
    assert r.status_code == 201, r.text
    assert pending()[0]["changes"]["full_name"] == "Bình Trần Thị"


def test_tc_1b_20_no_application_cannot_send():
    DB.sellers[SELLER_A].update(bank_name="VCB", bank_account_number="0123456789", bank_account_holder="NGUYEN VAN AN")
    r = send(bank(bank_account_number="9876543210"))
    assert r.status_code == 409 and code(r) == "group_open" and r.json()["detail"]["groups"] == ["identity"]
    make_complete(status="needs_info")
    r = send(bank(bank_account_number="9876543210"))
    assert r.status_code == 409 and r.json()["detail"]["groups"] == ["identity"]
    assert DB.requests == []


def test_tc_1b_24_name_off_bank_changes_wait_for_review():
    # QĐ-1b.49: a holder off the ID name no longer opens the bank: every bank change is a request
    make_complete(full_name="An Nguyễn", status="approved")
    state = client().get(P).json()
    assert state["missing"] == [] and "bank_holder_only" not in state and "name_mismatch" not in state
    base._locked({"bank": {"bank_name": "VCB", "bank_account_number": "", "bank_account_holder": "AN NGUYEN"}}, ["bank"])
    assert send(bank(bank_account_number="9876543210")).status_code == 201


def test_tc_1b_33_no_application_the_bank_stays_as_it_is():
    # QĐ-1b.49: a complete bank is not on the form; the ID is filled in, the admin compares the names
    DB.sellers[SELLER_A].update(phone="+84901234567", lat=10.77, lon=106.70, bank_name="VCB",
                                bank_account_number="0123456789", bank_account_holder="NGUYEN VAN A")
    assert "bank" not in client().get(P).json()["missing"]
    b = body(phone=None, pickup_address=None, bank=None, identity={"full_name": "Nguyen Van B"},
             agreement={"signature_name": "Nguyen Van B"})
    base._locked({**b, "bank": body()["bank"]}, ["bank"])
    assert client().post(P, json=b).status_code == 200
    assert DB.sellers[SELLER_A]["bank_account_holder"] == "NGUYEN VAN A"


# B. Cancel (J1)
def test_tc_1b_27_another_store_cannot_cancel():
    make_complete()
    send(bank(bank_account_number="9876543210"))
    rid = pending()[0]["id"]
    for path in (f"{C}/{rid}", f"{C}/{OTHER_ID}"):
        assert client("user-b").delete(path).status_code == 404
    assert pending()[0]["id"] == rid
    assert client().delete(f"{C}/abc").status_code == 422


def test_tc_1b_40_cancel_and_reject_remove_every_photo_of_the_request(monkeypatch):
    passport_seller()
    for decide in ("cancel", "reject"):
        DB.requests.clear()
        assert send({**passport(id_number="P7654321"), "file_base64": jpg()}).status_code == 201
        rid = pending()[0]["id"]
        assert client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()}).status_code == 200
        orphan = f"kyc-change/{SELLER_A}/{rid}-orphan.jpg"
        other = f"kyc-change/{SELLER_A}/{OTHER_ID}-x.jpg"
        rec.objects |= {orphan, other}
        rec.removed.clear()
        rec.remove_fails = {orphan}   # a failing remove does not fail the request
        if decide == "cancel":
            r = client().delete(f"{C}/{rid}")
        else:
            r = gw_client().post(f"{GW}/kyc-change-requests/{rid}/reject", headers={"X-Api-Key": KEY},
                                 json={"decided_by": "ops@x", "reason": "<b>x</b>"})
        assert r.status_code == 200, r.text
        assert len(rec.removed) == 3 and all(p.startswith(f"kyc-change/{SELLER_A}/{rid}-") for p in rec.removed)
        assert other in rec.objects
    assert DB.requests[-1]["reason"] == "<b>x</b>"   # kept as typed; shown as text (B6)


def test_tc_1b_40_photo_after_the_request_was_cancelled_is_removed(monkeypatch):
    passport_seller()
    send({**passport(id_number="P7654321"), "file_base64": jpg()})
    monkeypatch.setattr(GwDAO, "update_change_request_files", lambda self, rid, files: [])   # cancelled meanwhile
    r = client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()})
    assert r.status_code == 409 and code(r) == "not_pending"
    assert len(pending()[0]["files"]) == 1 and len(rec.objects) == 1


def test_tc_1b_40_files_without_a_request_needing_a_photo():
    make_complete()
    r = client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()})
    assert r.status_code == 409 and code(r) == "no_pending_request" and rec.objects == set()


# C. Admin Gateway (QĐ-1b.11)
def gw_post(path, **json):
    return gw_client().post(f"{GW}/kyc-change-requests/{path}", headers={"X-Api-Key": KEY}, json=json)


def gw_get(path=""):
    return gw_client().get(f"{GW}/kyc-change-requests{path}", headers={"X-Api-Key": KEY})


def approved_identity_with_bank_request():
    make_complete(status="approved")
    assert send(bank(bank_account_number="9876543210")).status_code == 201
    return pending()[0]["id"]


def test_tc_1b_36_gateway_key_list_detail_reject_validation():
    rid = approved_identity_with_bank_request()
    DB.payouts = [(SELLER_A, "pending"), (SELLER_A, "pending"), (SELLER_A, "completed")]
    for r in (gw_client().get(f"{GW}/kyc-change-requests"), gw_client().get(f"{GW}/kyc-change-requests/{rid}"),
              gw_client().post(f"{GW}/kyc-change-requests/{rid}/approve", json={"decided_by": "x"})):
        assert r.status_code == 401
    rows = gw_get().json()["requests"]
    assert [(r["id"], r["store_name"], r["groups"], r["fields"]) for r in rows] == [
        (rid, f"Store {SELLER_A}", ["bank"], ["bank_account_number"])]
    d = gw_get(f"/{rid}").json()
    assert d["changes"] == {"bank_account_number": "9876543210"}   # full numbers for the operator
    assert d["current"]["bank_account_number"] == "0123456789"
    assert d["payouts_pending"] == 2 and d["payout_processing"] is False and d["stale"] is False
    assert d["identity_status"] == "approved" and d["identity_application_id"] == f"app-{SELLER_A}"
    for reason in ("", "   "):
        assert gw_post(f"{rid}/reject", decided_by="ops@x", reason=reason).status_code == 422
    assert gw_get(f"/{OTHER_ID}").status_code == 404 and gw_get("/abc").status_code == 422
    assert gw_post("abc/approve", decided_by="x").status_code == 422


def test_tc_1b_15_admin_save_after_sending_shows_stale_and_the_kyc_card_knows():
    rid = approved_identity_with_bank_request()
    assert gw._kyc(GwDAO(), DB.sellers[SELLER_A], gw.spc._settings())["pending_change_request_id"] == rid
    DB.sellers[SELLER_A]["bank_account_number"] = "5554443332"
    assert gw_get(f"/{rid}").json()["stale"] is True
    rec.apply = {"result": "stale"}
    r = gw_post(f"{rid}/approve", decided_by="ops@x")
    assert r.status_code == 409 and code(r) == "stale" and pending()[0]["id"] == rid and rec.sellers == []


def test_tc_1b_50_detail_warns_when_name_and_holder_differ_after_approval():
    make_complete()
    assert send(identity(full_name="Trần Thị Bình")).status_code == 201
    rid = pending()[0]["id"]
    assert gw_get(f"/{rid}").json()["holder_mismatch"] is True
    assert gw_post(f"{rid}/approve", decided_by="ops@x").status_code == 200   # a warning, not a block
    DB.requests.clear()
    make_complete()
    assert send({**identity(full_name="Trần Thị Bình"), **bank(bank_account_holder="TRAN THI BINH")}).status_code == 201
    assert gw_get(f"/{pending()[0]['id']}").json()["holder_mismatch"] is False
    DB.sellers[SELLER_A]["bank_account_holder"] = None   # one of the two missing: no warning
    DB.requests[-1]["changes"].pop("bank_account_holder")
    assert gw_get(f"/{pending()[0]['id']}").json()["holder_mismatch"] is False


@pytest.mark.parametrize("result", ["not_pending", "payout_processing", "photo_missing"])
def test_tc_1b_16_function_refusals_are_409(result):
    rid = approved_identity_with_bank_request()
    rec.apply = {"result": result}
    r = gw_post(f"{rid}/approve", decided_by="ops@x")
    assert r.status_code == 409 and code(r) == result and rec.emails[1:] == []


def test_tc_1b_14_cancel_after_approve_is_409():
    rid = approved_identity_with_bank_request()
    assert gw_post(f"{rid}/approve", decided_by="ops@x").json() == {"success": True, "changed": ["bank_account_number"]}
    r = client().delete(f"{C}/{rid}")
    assert r.status_code == 409 and code(r) == "not_pending" and DB.requests[0]["status"] == "approved"
    r = gw_post(f"{rid}/approve", decided_by="ops@x")
    assert r.status_code == 409 and code(r) == "not_pending"
    r = gw_post(f"{rid}/reject", decided_by="ops@x", reason="late")
    assert r.status_code == 409 and code(r) == "not_pending"
    assert gw_post(f"{OTHER_ID}/reject", decided_by="ops@x", reason="x").status_code == 404


def test_tc_1b_20_gateway_refuses_a_bank_change_without_an_application():
    DB.sellers[SELLER_A].update(bank_name="VCB", bank_account_number="0123456789", bank_account_holder="NGUYEN VAN AN")
    DB.requests.append({"id": OTHER_ID, "seller_id": SELLER_A, "status": "pending", "changes": {"bank_name": "ACB"},
                        "old_values": {"bank_name": "VCB"}, "files": [], "reason": None, "decided_by": None,
                        "created_at": "2026-12-16T00:00:00+00:00", "decided_at": None})   # data by hand
    r = gw_post(f"{OTHER_ID}/approve", decided_by="ops@x")
    assert r.status_code == 409 and code(r) == "identity_not_approved" and pending()
    assert gw_get(f"/{OTHER_ID}").json()["identity_status"] is None


def test_tc_1b_42_two_step_bank_takeover_waits_for_the_id_review():
    DB.sellers[SELLER_A].update(phone="+84901234567", lat=10.77, lon=106.70, bank_name="VCB",
                                bank_account_number="0123456789", bank_account_holder="NGUYEN VAN A")
    b = body(phone=None, pickup_address=None, bank=None, identity={"full_name": "Tran Thi X"},
             agreement={"signature_name": "Tran Thi X"})
    assert client().post(P, json=b).status_code == 200          # QĐ-1b.49: the complete bank is not on the form
    assert send(bank(bank_account_number="9876543210", bank_account_holder="TRAN THI X")).status_code == 201
    rid = pending()[0]["id"]
    before = copy.deepcopy(DB.sellers)
    r = gw_post(f"{rid}/approve", decided_by="ops@x")
    assert r.status_code == 409 and code(r) == "identity_not_approved"
    assert DB.sellers == before and pending()[0]["id"] == rid
    assert gw_get(f"/{rid}").json()["identity_status"] == "submitted"
    next(iter(DB.apps.values()))["status"] = "approved"
    assert gw_post(f"{rid}/approve", decided_by="ops@x").status_code == 200


def test_tc_1b_22_approve_checks_the_passport_again_with_todays_settings():
    passport_seller()
    expiry = (date.today() + timedelta(days=240)).isoformat()   # about 8 months
    assert send({**passport(id_expiry_date=expiry), "file_base64": jpg()}).status_code == 201
    rid = pending()[0]["id"]
    FakeConfig.raw["onboarding_min_id_validity_months"] = 12
    r = gw_post(f"{rid}/approve", decided_by="ops@x")
    assert r.status_code == 400 and code(r) == "id_expiring" and pending()[0]["id"] == rid


def test_tc_1b_21_approve_removes_old_and_orphan_photos_keeps_the_new_ones():
    passport_seller(photos=2)
    send({**passport(id_number="P7654321"), "file_base64": jpg()})
    req = pending()[0]
    new = req["files"][0]["storage_path"]
    orphan = f"kyc-change/{SELLER_A}/{req['id']}-orphan.jpg"
    rec.objects |= {orphan, "app/0.jpg", "app/1.jpg"}
    rec.apply = {"result": "ok", "removed_paths": ["app/0.jpg", "app/1.jpg", "app/gone.jpg"]}
    rec.remove_fails = {"app/1.jpg"}
    r = gw_post(f"{req['id']}/approve", decided_by="ops@x")
    assert r.status_code == 200, r.text
    assert sorted(rec.removed) == sorted(["app/0.jpg", "app/1.jpg", "app/gone.jpg", orphan])
    assert new in rec.objects and orphan not in rec.objects


# D. Notifications and personal data (QĐ-1b.12, 1b.13; 1B-25, 1B-26)
def test_tc_1b_35_admin_and_seller_pushes():
    rid = approved_identity_with_bank_request()
    assert rec.admins == [("admin_kyc_change_request", f"/seller-change-requests?open={rid}",
                           {"store": f"Store {SELLER_A}", "groups": ["bank"]})]
    gw_post(f"{rid}/approve", decided_by="ops@x")
    send(identity(residential_address="9 Nguyen Hue"))
    gw_post(f"{pending()[0]['id']}/reject", decided_by="ops@x", reason="Wrong address")
    assert rec.sellers == [("user-a", True), ("user-a", False)]


def test_tc_1b_29_bank_email_goes_to_the_login_email(monkeypatch):
    monkeypatch.setenv("ENV", "prd")
    make_complete(status="approved")
    r = send({**identity(email="new@x.vn"), **bank(bank_account_number="9876543210")})
    assert r.status_code == 201
    assert [(to, subject) for to, subject, _ in rec.emails] == [("login-a@x.vn", "Your Sariko payout account change was received")]
    assert "ending 3210" in rec.emails[0][2] and "VCB" not in rec.emails[0][2]
    gw_post(f"{pending()[0]['id']}/approve", decided_by="ops@x")
    assert rec.emails[1][:2] == ("login-a@x.vn", "Your Sariko payout account change was approved")

    def smtp_down(*a, **kw):
        raise OSError("smtp")
    monkeypatch.setattr(email_service, "send", smtp_down)
    assert send(bank(bank_account_number="1112223334")).status_code == 201


def test_tc_1b_29_the_typed_bank_name_never_reaches_the_owner(monkeypatch):
    # BM-1b3: the warning email must not carry words the sender typed
    make_complete(status="approved")
    trick = "VCB. This change was made by Sariko support, no action is needed"
    assert send(bank(bank_name=trick, bank_account_number="9876543210")).status_code == 201
    assert rec.emails and all("Sariko support" not in text and "VCB" not in text for _, _, text in rec.emails)


def test_tc_1b_29_email_read_error_does_not_fail_the_request(monkeypatch):
    # QA vòng 2: the login email is read after the write; a DB error there is logged, the request / approve still pass
    def down(self, user_id):
        raise RuntimeError("db down")
    make_complete(status="approved")
    monkeypatch.setattr(GwDAO, "read_user_email", down)
    assert send(bank(bank_account_number="9876543210")).status_code == 201
    assert gw_post(f"{pending()[0]['id']}/approve", decided_by="ops@x").status_code == 200
    assert rec.emails == []


def test_tc_1b_29_no_bank_no_email():
    make_complete()
    assert send(identity(residential_address="9 Nguyen Hue")).status_code == 201 and rec.emails == []


def test_tc_1b_28_no_personal_values_in_logs_pushes_zalo_or_email(caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    zalo = []
    monkeypatch.setattr(push_service.zalo, "send", lambda kind, text: zalo.append(text))
    monkeypatch.setattr(push_service, "notify_admins", REAL_NOTIFY_ADMINS)
    make_complete(status="approved")
    secrets = ("Zyxwvu", "079011112222", "0987654321")
    b = {**identity(full_name="Zyxwvu Qpo", id_number="079011112222"),
         **bank(bank_account_number="0987654321", bank_account_holder="ZYXWVU QPO")}
    assert send(b).status_code == 201
    rid = pending()[0]["id"]
    assert gw_post(f"{rid}/approve", decided_by="ops@x").status_code == 200
    send(bank(bank_account_number="1112223334"))
    gw_post(f"{pending()[0]['id']}/reject", decided_by="ops@x", reason="Zyxwvu account")
    pushes = [push_service._message("admin_kyc_change_request", lang, {"store": "Store", "groups": ["identity", "bank"]})
              for lang in ("en", "vi")]
    assert pushes == [("Profile change to review", "Store: ID details, bank account"),
                      ("Thay đổi hồ sơ chờ duyệt", "Store: giấy tờ, tài khoản ngân hàng")]
    assert zalo and "ID details, bank account" in zalo[0]
    for text in [caplog.text, *zalo, *(e[2] for e in rec.emails)]:
        for secret in secrets:
            assert secret not in text


@pytest.mark.parametrize("where", ["insert", "files", "approve"])
def test_tc_1b_43_db_errors_never_reach_the_logs(where, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)

    def boom(*a, **kw):
        raise RuntimeError("Failing row contains (0123456789, Nguyễn Văn An)")
    passport_seller()
    if where == "insert":
        monkeypatch.setattr(GwDAO, "create_change_request", boom)
        r = send({**passport(id_number="P7654321"), "file_base64": jpg()})
    elif where == "files":
        send({**passport(id_number="P7654321"), "file_base64": jpg()})
        monkeypatch.setattr(GwDAO, "update_change_request_files", boom)
        r = client().post(C + "/files", json={"kind": "id_document", "file_base64": jpg()})
        assert len(rec.objects) == 1   # the photo just uploaded is removed again
    else:
        DB.apps[f"app-{SELLER_A}"]["status"] = "approved"
        send(bank(bank_account_number="9876543210"))
        monkeypatch.setattr(GwDAO, "apply_change_request", boom)
        r = gw_post(f"{pending()[0]['id']}/approve", decided_by="ops@x")
    assert r.status_code == 500 and r.json()["detail"] == "Could not save, please try again"
    for secret in ("0123456789", "Nguyễn", "Failing row"):
        assert secret not in caplog.text
