"""One-time AI Studio login code (docs/dev/20261123-studio-integration QĐ-4): POST /studio/login-code for a listed
store's seller, POST /studio/whoami for the Studio server (X-Studio-Key) trades it for the slug. TC-6, 7, 15, 19."""
import base64
import hashlib
import hmac
import time

import pytest

import apis.studio as studio

KEY, SECRET = "studio-test-key", "login-test-secret"
PROFILES = {"u-nora": {"slug": "nora", "is_listed": True}, "u-hidden": {"slug": "hidden", "is_listed": False}}
LISTED = {"nora": True, "teresa": True, "hidden": False}


class FakeStores:
    def read_seller_profile_by_user_id(self, user_id):
        return PROFILES.get(user_id)

    def is_slug_listed(self, slug):
        return LISTED.get(slug, False)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("STUDIO_API_KEY", KEY)
    monkeypatch.setenv("STUDIO_LOGIN_SECRET", SECRET)
    monkeypatch.setattr(studio, "DAOSellerProfiles", FakeStores)
    LISTED["nora"] = True


@pytest.fixture
def login(api, env):
    return lambda user: api(studio.router, user=user).post("/studio/login-code")


@pytest.fixture
def whoami(api, env):
    client = api(studio.router, user=None)
    return lambda code, key=KEY: client.post("/studio/whoami", json={"code": code}, headers={"X-Studio-Key": key})


def code_for(user="u-nora", api=None):
    return api(studio.router, user=user).post("/studio/login-code").json()["code"]


def forge(slug, exp, secret=SECRET):
    payload = f"{slug}.{exp}"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{sig}".encode()).decode()


def test_tc6_login_code(api, env, login):
    real = api(studio.router, user=None)
    assert real.post("/studio/login-code").status_code == 403                     # no token: every route of the app says 403
    assert real.post("/studio/login-code", headers={"Authorization": "Bearer x"}).status_code == 401
    assert login("u-buyer").status_code == 403                                     # not a seller
    assert login("u-hidden").status_code == 403                                    # store not listed
    res = login("u-nora")
    assert res.status_code == 200
    assert res.json()["expires_in"] == 60 and res.json()["code"]


def test_tc7_whoami(api, whoami, monkeypatch):
    code = code_for(api=api)
    assert whoami(code).json() == {"success": True, "slug": "nora"}
    tampered = code[:-6] + ("A" if code[-6] != "A" else "B") + code[-5:]
    assert whoami(tampered).status_code == 401
    assert whoami(code, key="wrong").status_code == 401
    now = time.time()
    monkeypatch.setattr(studio.time, "time", lambda: now + 61)
    assert whoami(code).status_code == 401


def test_tc15_secret_off_and_api_key_cannot_sign(api, env, login, whoami, monkeypatch):
    assert whoami(forge("nora", int(time.time()) + 60, secret=KEY)).status_code == 401   # signed with the Studio's key
    monkeypatch.setenv("STUDIO_LOGIN_SECRET", "")
    assert login("u-nora").status_code == 503
    assert whoami(forge("nora", int(time.time()) + 60, secret="")).status_code == 503


def test_tc19_bad_codes_are_401_never_500(api, whoami):
    exp = int(time.time()) + 60
    for bad in ["", "not base64 !", "@@@", base64.urlsafe_b64encode(b"no-dots").decode(),
                base64.urlsafe_b64encode(b"nora.abc.def").decode(), base64.urlsafe_b64encode(b"\xff\xfe.1.2").decode(),
                "é", forge("nora", "soon")]:
        assert whoami(bad).status_code == 401, bad
    assert whoami("x" * 600).status_code == 422
    # a code of store A never answers store B; the same code twice in its 60 s works twice
    teresa = forge("teresa", exp)
    assert whoami(teresa).json()["slug"] == "teresa" and whoami(teresa).json()["slug"] == "teresa"
    # store unlisted after the code was made
    nora = code_for(api=api)
    LISTED["nora"] = False
    assert whoami(nora).status_code == 401
