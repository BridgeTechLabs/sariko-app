"""Event / promotion push opt-in (flow 20261212-admin-announcements wave A, TC-A1..A6, A5b, A17). The DAO is faked with
the same conditional update as the real one (switch only matches a row in the other state); the table itself:
tests/sql/g23_promo_push_consent.sql.

Run from tests/backend:  pytest unit/test_promo_push.py
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from apis import users
from core.store_hours import VN_TZ
from dao.dao_admin_config import DAOAdminConfig

FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src"   # CI mounts frontend/src at /frontend/src


class FakeConfig:
    raw = {}

    def get_positive_int(self, key, default):
        return DAOAdminConfig._positive_int(key, self.raw.get(key), default)


class FakeDAO:
    on_at = {}      # user_id -> promo_push_at (None = off)
    history = []    # history_promo_push_consent rows

    def is_on(self, user_id):
        return bool(self.on_at.get(user_id))

    def count_changes_since(self, user_id, since):
        since = datetime.fromisoformat(since)
        return sum(r["user_id"] == user_id and r["created_at"] >= since for r in self.history)

    def switch(self, user_id, on, now):
        if bool(self.on_at.get(user_id)) == on:
            return False
        self.on_at[user_id] = now if on else None
        return True

    def add_history(self, user_id, on, locale, consent_text, source):
        self.history.append({"user_id": user_id, "opted_in": on, "locale": locale, "consent_text": consent_text,
                             "source": source, "created_at": datetime.now(VN_TZ)})


@pytest.fixture
def fake(monkeypatch):
    FakeConfig.raw = {}
    FakeDAO.on_at, FakeDAO.history = {}, []
    monkeypatch.setattr(users, "DAOPromoPush", FakeDAO)
    monkeypatch.setattr(users, "DAOAdminConfig", FakeConfig)
    return FakeDAO


@pytest.fixture
def client(api, fake):
    return api(users.router)


def put(client, **body):
    return client.put("/users/me/promo-push", json={"on": True, "locale": "vi", "source": "account", **body})


def test_tc_a1_turn_on_writes_state_and_history(client, fake):
    r = put(client)
    assert r.status_code == 200 and r.json() == {"on": True}
    assert fake.on_at["u1"]
    assert [(h["opted_in"], h["locale"], h["consent_text"], h["source"]) for h in fake.history] == [
        (True, "vi", users.PROMO_PUSH_CONSENT_TEXT["vi"], "account")]


def test_tc_a2_on_again_writes_nothing(client, fake):
    put(client)
    r = put(client)
    assert r.status_code == 200 and r.json() == {"on": True}
    assert len(fake.history) == 1


def test_tc_a3_turn_off(client, fake):
    put(client)
    r = put(client, on=False, locale="en-PH")
    assert r.status_code == 200 and r.json() == {"on": False}
    assert fake.on_at["u1"] is None
    assert [h["opted_in"] for h in fake.history] == [True, False]
    assert fake.history[1]["consent_text"] == users.PROMO_PUSH_CONSENT_TEXT["en-PH"]


@pytest.mark.parametrize("payload", [
    {"on": True, "locale": "fr", "source": "account"},
    {"on": True, "locale": "vi", "source": "x"},
    {"locale": "vi", "source": "account"},
    {"on": "yes", "locale": "vi", "source": "account"},
])
def test_tc_a4_bad_body_422(client, fake, payload):
    r = client.put("/users/me/promo-push", json=payload)
    assert r.status_code == 422
    assert fake.history == [] and fake.on_at == {}


def test_tc_a4_no_token(api, fake):
    """403, not 401: HTTPBearer (core/auth.py) answers a missing header with 403 on every app route."""
    client = api(users.router, user=None)
    assert client.put("/users/me/promo-push", json={"on": True, "locale": "vi", "source": "account"}).status_code == 403
    assert client.get("/users/me/promo-push").status_code == 403
    assert fake.history == []


@pytest.mark.parametrize("source", ["account", "seller_settings", "invite_order", "invite_paskulitan"])
def test_tc_a4_every_source_200(client, fake, source):
    assert put(client, source=source).status_code == 200
    assert fake.history[0]["source"] == source


def test_tc_a5b_daily_limit(client, fake):
    fake.history = [{"user_id": "u1", "created_at": datetime.now(VN_TZ) - timedelta(days=1)}] * 20  # yesterday (VN)
    assert put(client).status_code == 200                                                         # new VN day: allowed
    fake.history = [{"user_id": "u1", "created_at": datetime.now(VN_TZ)}] * 20
    fake.on_at = {}
    r = put(client)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_changes"
    assert fake.on_at == {} and len(fake.history) == 20
    FakeConfig.raw = {"promo_push_changes_per_day": 21}                                           # admin raised it
    assert put(client).status_code == 200 and len(fake.history) == 21


def test_tc_a5b_turning_off_never_capped(client, fake):
    fake.on_at = {"u1": "2026-12-12T10:00:00+07:00"}
    fake.history = [{"user_id": "u1", "created_at": datetime.now(VN_TZ)}] * 20
    r = put(client, on=False)
    assert r.status_code == 200 and r.json() == {"on": False}
    assert fake.on_at["u1"] is None and fake.history[-1]["opted_in"] is False and len(fake.history) == 21


def test_bm_a1_history_fails_state_goes_back(client, fake, monkeypatch):
    def boom(*args):
        raise Exception("connection dropped")
    monkeypatch.setattr(FakeDAO, "add_history", boom)
    assert put(client).status_code == 500
    assert client.get("/users/me/promo-push").json() == {"on": False} and fake.history == []


def test_tc_a5_client_consent_text_ignored(client, fake):
    r = put(client, consent_text="I agree to everything", locale="en-PH")
    assert r.status_code == 200
    assert fake.history[0]["consent_text"] == users.PROMO_PUSH_CONSENT_TEXT["en-PH"]


@pytest.mark.parametrize("locale", ["en-PH", "vi"])
def test_tc_a6_i18n_matches_server_text(locale):
    messages = json.loads((FRONTEND / "i18n" / "locales" / f"{locale}.json").read_text(encoding="utf-8"))
    assert messages["promo_push"]["consent_text"] == users.PROMO_PUSH_CONSENT_TEXT[locale]


def test_tc_a17_get_state_per_user(api, fake):
    me, other = api(users.router, user="u1"), api(users.router, user="u2")
    assert me.get("/users/me/promo-push").json() == {"on": False}
    put(me)
    assert me.get("/users/me/promo-push").json() == {"on": True}
    assert other.get("/users/me/promo-push").json() == {"on": False}
