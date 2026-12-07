"""Paskulitan credit sign-up (flow 20261204-paskulitan, wave 1). DAO, settings and Turnstile are faked; the
cap / duplicate rules of register_campaign are copied into FakeDAO.register (the SQL itself: tests/sql/g18_paskulitan.sql).

Run from tests/backend:  pytest unit/test_paskulitan.py
"""
import logging
from datetime import datetime, timezone

import pytest

from apis import onboarding, paskulitan
from dao.dao_admin_config import DAOAdminConfig

PASSWORD = "Pw-TEST-9f3k"
OPEN_NOW = datetime(2026, 12, 13, 5, 0, tzinfo=timezone.utc)   # party day, noon in Vietnam


class AuthError(Exception):
    def __init__(self, code):
        super().__init__(f"auth error {code}")
        self.code = code


class FakeConfig:
    raw = {}

    def get_positive_ints(self, defaults):
        return {k: DAOAdminConfig._positive_int(k, self.raw.get(k), d) for k, d in defaults.items()}


class FakeDAO:
    rows = []          # campaign_registrations
    accounts = {}      # auth users: id -> email (lower case)
    created = []       # create_confirmed_user calls
    force = None       # register() answer to force ('duplicate' / 'full'), None = real rules
    create_error = None

    def count(self, campaign):
        return sum(r["campaign"] == campaign for r in self.rows)

    def has(self, campaign, column, value):
        return any(r["campaign"] == campaign and r[column] == value for r in self.rows)

    def register(self, campaign, user_id, email_normalized, cap, consent_text, consent_locale):
        if self.force:
            return self.force
        if self.has(campaign, "user_id", user_id) or self.has(campaign, "email_normalized", email_normalized):
            return "duplicate"
        if self.count(campaign) >= cap:
            return "full"
        self.rows.append({"campaign": campaign, "user_id": user_id, "email_normalized": email_normalized,
                          "consent_text": consent_text, "consent_locale": consent_locale})
        return "ok"

    def create_confirmed_user(self, email, password, fullname):
        self.created.append({"email": email, "password": password, "fullname": fullname})
        if self.create_error:
            raise self.create_error
        if email.lower() in self.accounts.values():
            raise AuthError("email_exists")
        user_id = f"user-{len(self.accounts) + 1}"
        self.accounts[user_id] = email.lower()
        return user_id

    def auth_email(self, user_id):
        return self.accounts[user_id]


@pytest.fixture
def fake(monkeypatch):
    FakeConfig.raw = {}
    FakeDAO.rows, FakeDAO.accounts, FakeDAO.created = [], {"u1": "ana.reyes@yahoo.com"}, []
    FakeDAO.force = FakeDAO.create_error = None
    monkeypatch.setattr(paskulitan, "DAOCampaignRegistrations", FakeDAO)
    monkeypatch.setattr(paskulitan, "DAOAdminConfig", FakeConfig)
    monkeypatch.setattr(paskulitan, "_verify_turnstile", lambda token, ip: None)
    set_now(monkeypatch, OPEN_NOW)
    return FakeDAO


def set_now(monkeypatch, instant):
    """Only datetime.now(tz) is pinned, to an instant in UTC like the CI machine."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz)
    monkeypatch.setattr(paskulitan, "datetime", Clock)


@pytest.fixture
def client(api, fake):
    return api(paskulitan.router)


def signup(client, **body):
    payload = {"fullname": "Maria Santos", "email": "maria.santos@gmail.com", "password": PASSWORD,
               "consent": True, "locale": "en-PH", "turnstile_token": "tok", **body}
    return client.post("/paskulitan/signup", json=payload)


def test_tc1_normalize_email():
    assert paskulitan.normalize_email("A.Na+tiec@Gmail.com") == "ana@gmail.com"
    assert paskulitan.normalize_email(" ana@googlemail.com ") == "ana@gmail.com"
    assert paskulitan.normalize_email("a.n.a@gmail.com") == "ana@gmail.com"
    assert paskulitan.normalize_email("Ana+x@Yahoo.com") == "ana@yahoo.com"
    assert paskulitan.normalize_email("a.na@yahoo.com") == "a.na@yahoo.com"
    assert paskulitan.normalize_email("a.na@yahoo.com") != paskulitan.normalize_email("ana@yahoo.com")
    for bad in ("+tiec@gmail.com", ".@gmail.com", "ana@", "ana@@x.com", "no-at-sign", "@x.com"):
        assert paskulitan.normalize_email(bad) is None, bad


def test_tc2_signup_creates_confirmed_account_and_row(client, fake):
    r = signup(client, fullname="  Maria Santos ")
    assert r.status_code == 201, r.text
    assert fake.created == [{"email": "maria.santos@gmail.com", "password": PASSWORD, "fullname": "Maria Santos"}]
    assert fake.rows == [{"campaign": "paskulitan", "user_id": "user-2", "email_normalized": "mariasantos@gmail.com",
                          "consent_text": paskulitan.CONSENT_TEXT["en-PH"], "consent_locale": "en-PH"}]


def test_tc3_normalized_email_already_registered(client, fake):
    fake.rows.append({"campaign": "paskulitan", "user_id": "x", "email_normalized": "ana@gmail.com"})
    r = signup(client, email="A.na+x@gmail.com")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"
    assert fake.created == []


def test_tc4_email_has_an_account(client, fake):
    fake.accounts["other"] = "maria.santos@gmail.com"
    r = signup(client)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "email_taken"
    assert fake.rows == []


def test_tc5_turnstile_failed(client, fake, monkeypatch):
    def refuse(token, ip):
        raise onboarding._error(400, "captcha_failed", "Captcha check failed")
    monkeypatch.setattr(paskulitan, "_verify_turnstile", refuse)
    r = signup(client)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "captcha_failed"
    assert fake.created == [] and fake.rows == []


@pytest.mark.parametrize("raw, state, code", [
    ({"paskulitan_open_from": 20261214}, "not_yet", "not_open"),
    ({"paskulitan_open_until": 20261212}, "closed", "not_open"),
    ({"paskulitan_signup_cap": 1}, "full", "full"),
])
def test_tc6_window_and_cap(client, fake, raw, state, code):
    fake.rows.append({"campaign": "paskulitan", "user_id": "x", "email_normalized": "x@x.com"})
    FakeConfig.raw = raw
    assert client.get("/paskulitan/status").json()["state"] == state
    r = signup(client)
    assert r.status_code == 403 and r.json()["detail"]["code"] == code
    r = client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == code
    assert fake.created == [] and len(fake.rows) == 1


def test_status_numbers_come_from_settings(client, fake):
    FakeConfig.raw = {"paskulitan_voucher_vnd": 25000}
    body = client.get("/paskulitan/status", params={"locale": "vi"}).json()
    assert body == {"state": "open", "opens_on": "2026-12-08", "closes_on": "2026-12-20", "voucher_vnd": 25000,
                    "voucher_count": 5, "voucher_valid_from": None, "voucher_valid_until": None,
                    "consent_text": paskulitan.CONSENT_TEXT["vi"]}
    assert client.get("/paskulitan/status", params={"locale": "xx"}).json()["consent_text"] == paskulitan.CONSENT_TEXT["en-PH"]


@pytest.mark.parametrize("raw, expected", [
    ({}, (None, None)),                                                                          # TC-30 not set
    ({"paskulitan_voucher_valid_from": 99991231, "paskulitan_voucher_valid_until": 99991231}, (None, None)),
    ({"paskulitan_voucher_valid_from": 20261214, "paskulitan_voucher_valid_until": 20270301},
     ("2026-12-14", "2027-03-01")),                                                              # TC-31
    ({"paskulitan_voucher_valid_from": 20261214}, (None, None)),                                 # TC-32 only one set
])
def test_tc30_32_voucher_dates(client, fake, raw, expected):
    FakeConfig.raw = raw
    body = client.get("/paskulitan/status").json()
    assert (body["voucher_valid_from"], body["voucher_valid_until"]) == expected
    assert "min_order_vnd" not in body                                                           # TC-33


def test_tc8_register_twice_then_me(client, fake):
    assert client.get("/paskulitan/me").json() == {"registered": False}
    r1 = client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"})
    r2 = client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"})
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert len(fake.rows) == 1 and fake.rows[0]["email_normalized"] == "ana.reyes@yahoo.com"   # email from the account
    assert client.get("/paskulitan/me").json() == {"registered": True}


def test_register_email_of_another_guest(client, fake):
    fake.rows.append({"campaign": "paskulitan", "user_id": "x", "email_normalized": "ana.reyes@yahoo.com"})
    r = client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"


@pytest.mark.parametrize("body", [{"consent": False}, {"password": "1234567"}, {"fullname": "   "}, {"locale": "xx"}])
def test_tc10_tc29a_invalid_body_is_422(client, fake, body):
    r = signup(client, **body)
    assert r.status_code == 422, r.text
    assert fake.created == [] and fake.rows == []


def test_tc18_consent_text_of_the_locale(client, fake):
    assert signup(client, locale="vi").status_code == 201
    assert client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"}).status_code == 201
    assert [(r["consent_text"], r["consent_locale"]) for r in fake.rows] == [
        (paskulitan.CONSENT_TEXT["vi"], "vi"), (paskulitan.CONSENT_TEXT["en-PH"], "en-PH")]
    r = client.post("/paskulitan/register", json={"consent": False, "locale": "en-PH"})
    assert r.status_code == 422


def test_tc20_duplicate_after_account_created(client, fake):
    fake.force = "duplicate"
    r = signup(client)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_registered"
    assert "user-2" in fake.accounts   # account kept


def test_full_after_account_created(client, fake):
    fake.force = "full"
    r = signup(client)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "full"
    assert "user-2" in fake.accounts


@pytest.mark.parametrize("instant, state", [
    (datetime(2026, 12, 7, 16, 59, 59, tzinfo=timezone.utc), "not_yet"),   # 07/12 23:59:59 VN
    (datetime(2026, 12, 7, 17, 0, 0, tzinfo=timezone.utc), "open"),        # 08/12 00:00:00 VN
    (datetime(2026, 12, 20, 16, 59, 59, tzinfo=timezone.utc), "open"),     # 20/12 23:59:59 VN
    (datetime(2026, 12, 20, 17, 0, 0, tzinfo=timezone.utc), "closed"),     # 21/12 00:00:00 VN
])
def test_tc23_vietnam_day_boundaries(client, fake, monkeypatch, instant, state):
    set_now(monkeypatch, instant)
    assert client.get("/paskulitan/status").json()["state"] == state
    assert signup(client).status_code == (201 if state == "open" else 403)


def test_bad_date_setting_falls_back(client, fake):
    FakeConfig.raw = {"paskulitan_open_until": 20261399}
    assert client.get("/paskulitan/status").json()["closes_on"] == "2026-12-20"


@pytest.mark.parametrize("email", ["+tiec@gmail.com", ".@gmail.com", "ana@", "ana@@x.com"])
def test_tc24_bad_email_is_422_without_create(client, fake, email):
    r = signup(client, email=email)
    assert r.status_code == 422 and fake.created == []


def test_supabase_refuses_email_format_is_422(client, fake):
    fake.create_error = AuthError("validation_failed")
    assert signup(client, email="ana@x").status_code == 422


def test_tc25_registered_user_gets_200_when_closed(client, fake):
    fake.rows.append({"campaign": "paskulitan", "user_id": "u1", "email_normalized": "ana.reyes@yahoo.com"})
    FakeConfig.raw = {"paskulitan_open_until": 20261201, "paskulitan_signup_cap": 1}
    r = client.post("/paskulitan/register", json={"consent": True, "locale": "en-PH"})
    assert r.status_code == 200 and len(fake.rows) == 1


def test_tc26a_consent_at_from_body_is_ignored(client, fake):
    assert signup(client, consent_at="2020-01-01").status_code == 201
    assert "consent_at" not in fake.rows[0]   # the DB default now() sets it; register() takes no such argument


def test_tc28_password_never_logged(client, fake, caplog):
    caplog.set_level(logging.DEBUG)
    signup(client, consent=False)                       # 422
    fake.accounts["other"] = "maria.santos@gmail.com"
    signup(client)                                      # 409 email_taken
    fake.create_error = RuntimeError("supabase down")
    assert signup(client, email="new@x.com").status_code == 500
    assert caplog.records and PASSWORD not in caplog.text
