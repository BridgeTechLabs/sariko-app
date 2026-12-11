"""Paskulitan vouchers at checkout (flow 20261207-voucher wave 2a, ADR 0006), TCs V1-V29 that run without a database.
V7 / V8 / V22 (unique index, phone primary key, CHECK) are tests/sql/g20_vouchers.sql on DEV.
V24 (activation emails) is on hold with the email job (Jack 07/12).

Run from tests/backend:  pytest unit/test_vouchers.py
"""
import hashlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException

import apis.orders as orders
import apis.vouchers as vouchers
import services.paskulitan_vouchers as job
from schemas import Schema
from services import vnpay_query, zalo
from services.lalamove_service import QuotationResult

VOUCHER = "11111111-2222-4333-8444-555555555555"
SETTINGS = {"paskulitan_voucher_enabled": 1, "paskulitan_voucher_vnd": 20000, "paskulitan_voucher_count": 5,
            "paskulitan_voucher_valid_from": 20261214, "paskulitan_voucher_valid_until": 20270301,
            "vnpay_min_amount_vnd": 10000, "paskulitan_voucher_alert_per_hour": 3}

created = []       # kwargs of every DAOOrders.create_order call
claims = {}        # phone -> account (voucher_claims)
state = {}         # per-test knobs


class FakeConfig:
    def get_positive_ints(self, defaults):
        return {k: SETTINGS.get(k, d) for k, d in defaults.items()}

    def get_positive_int(self, key, default):
        return SETTINGS.get(key, default)

    def get_int_in_range(self, key, default, lo, hi):
        return SETTINGS.get(key, default)

    def get_tax_rate(self, _):
        return Decimal("0.1")


class FakeCartItems:
    def read_cart_items_by_user_id(self, user_id):
        return {"id": "cart", "seller_id": "seller", "cart_items": [
            {"quantity": 1, "food_items": {"name": "Turon", "seller_id": "seller", "price": state["price"],
                                           "is_available": True, "preorder_day": 1},
             "food_item_variants": None}]}


class FakeOrders:
    def read_orders_by_user_id(self, user_id):
        return []

    def create_order(self, **kw):
        if state.get("insert_error"):
            raise Exception(state["insert_error"])
        created.append(kw)
        return {"id": "order", **kw}


class FakeSellers:
    def read_seller_order_info(self, seller_id):
        return {"user_id": "seller-user", "is_open": True, "commission_rate": Decimal("0.1"), "address": "Q1",
                "lat": 10.77, "lon": 106.70, "store_name": "Bếp A", "phone": "0901 111 111"}


class FakeOrderItems:
    def create_order_items_from_cart(self, **kw):
        pass


class FakeCarts:
    def delete_cart(self, **kw):
        pass


class FakeLalamove:
    def get_quotation(self, **kw):
        return QuotationResult(quotation_id="q", stop_id_0="s0", stop_id_1="s1", total_fee=state["fee"],
                               currency="VND", distance_km=3.2)


class FakeVouchers:
    def read(self, voucher_id, user_id):
        return {"id": VOUCHER, "campaign": "paskulitan", "value_vnd": 20000} if user_id == "buyer" and voucher_id == VOUCHER else None

    def claim_phone(self, campaign, phone, user_id):
        return claims.setdefault(phone, user_id)

    def claimed_phones(self, campaign, user_id):
        return {p for p, u in claims.items() if u == user_id}

    def read_wallet(self, user_id):
        return state.get("wallet", [])

    def activate(self, token_hash, count, value_vnd):
        state["activated"] = (token_hash, count, value_vnd)
        return "maria.s@gmail.com" if token_hash == hashlib.sha256(b"good").hexdigest() else None

    def count_orders_since(self, since):
        return state.get("recent", 0)


class FakeUsers:
    def get_users(self, user_id):
        return {"name": "Maria", "phone": state.get("profile_phone")}


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    created.clear()
    claims.clear()
    state.clear()
    # the buyer has a VN mobile on the profile, like real buyers (QĐ-E4 refuses a voucher order with no phone at all)
    state.update(price=100000, fee=25000, today=date(2026, 12, 20), profile_phone="0909 000 001")
    for module, name, fake in [(orders, "DAOCartItems", FakeCartItems), (orders, "DAOOrders", FakeOrders),
                               (orders, "DAOSellerProfiles", FakeSellers), (orders, "DAOAdminConfig", FakeConfig),
                               (orders, "DAOOrderItems", FakeOrderItems), (orders, "DAOCarts", FakeCarts),
                               (vouchers, "DAOAdminConfig", FakeConfig), (vouchers, "DAOVouchers", FakeVouchers),
                               (vouchers, "DAOUsers", FakeUsers), (job, "DAOAdminConfig", FakeConfig),
                               (job, "DAOVouchers", FakeVouchers)]:
        monkeypatch.setattr(module, name, fake)
    monkeypatch.setattr(orders, "get_lalamove_service", lambda: FakeLalamove())
    monkeypatch.setattr(vouchers, "today", lambda: state["today"])


def place(method="delivery", voucher=VOUCHER, user="buyer", client_fee=None, **extra):
    fields = {"delivery_method": method, "delivery_appointment": datetime.now(timezone.utc) + timedelta(days=2),
              "voucher_id": voucher, **extra}
    if method == "delivery":
        fields |= {"delivery_address": "D7", "delivery_lat": 10.73, "delivery_lon": 106.72,
                   "delivery_fee": state["fee"] if client_fee is None else client_fee}
    return orders.create_order(Schema.RequestCreateOrder(**fields), user={"id": user})


def refused(code, **kw):
    with pytest.raises(HTTPException) as e:
        place(**kw)
    assert e.value.detail["code"] == code, e.value.detail
    assert created == []
    return e.value


# V1: discount on dishes, VNPay total drops, the seller's money does not
def test_v1_discount_and_unchanged_seller_money():
    place(voucher=None)
    place(receiver_phone="0902 222 222")
    plain, with_voucher = created
    assert with_voucher["discount_amount"] == 20000 and with_voucher["voucher_id"] == VOUCHER
    assert with_voucher["total_amount"] == 100000 + 25000 - 20000
    for key in ("subtotal", "commission_amount", "vat_amount", "payout_amount"):
        assert with_voucher[key] == plain[key]
    assert "voucher_id" not in plain and "discount_amount" not in plain   # an order without voucher inserts as before


# V9: the three cases of Jack's formula (QĐ-V4); never a 0 ₫ order, never off the delivery fee
def test_v9a_delivery_small_dishes_pays_the_fee():
    state["price"] = 15000
    place()
    assert (created[0]["discount_amount"], created[0]["total_amount"]) == (15000, 25000)


def test_v9b_pickup_stops_at_vnpay_minimum():
    state["price"] = 15000
    place(method="pickup")
    assert (created[0]["discount_amount"], created[0]["total_amount"]) == (5000, 10000)


def test_v9c_pickup_below_minimum_refused():
    state["price"] = 8000
    refused("voucher_not_applicable", method="pickup")


@pytest.mark.parametrize("value, subtotal, fee, want", [(20000, 100000, 25000, 20000), (20000, 15000, 25000, 15000),
                                                       (20000, 15000, 0, 5000), (20000, 10000, 0, 0), (20000, 8000, None, -2000)])
def test_v9_formula(value, subtotal, fee, want):
    assert vouchers.discount(value, Decimal(subtotal), fee, 10000) == want


# V10: a changed delivery fee refuses before any voucher work; the retry uses the new fee
def test_v10_fee_changed_holds_nothing():
    state["price"] = 15000
    with pytest.raises(HTTPException) as e:
        place(client_fee=20000, receiver_phone="0902 222 222")
    assert e.value.detail["code"] == "delivery_fee_changed" and created == [] and claims == {}
    state["fee"] = 30000
    place(receiver_phone="0902 222 222")
    assert (created[0]["discount_amount"], created[0]["total_amount"]) == (15000, 30000)


# V11: only voucher_id comes from the client
def test_v11_client_amounts_are_ignored():
    place(discount_amount=999999, total_amount=1, subtotal=1)
    assert (created[0]["discount_amount"], created[0]["total_amount"]) == (20000, 105000)


# V12: Vietnam calendar days, last day usable, switch off
@pytest.mark.parametrize("day, ok", [(date(2026, 12, 13), False), (date(2026, 12, 14), True),
                                     (date(2027, 3, 1), True), (date(2027, 3, 2), False)])
def test_v12_dates(day, ok):
    state["today"] = day
    if ok:
        assert place()["success"]
    else:
        refused("voucher_not_applicable")


def test_v12_switch_off(monkeypatch):
    monkeypatch.setitem(SETTINGS, "paskulitan_voucher_enabled", 0)
    refused("voucher_not_applicable")
    assert place(voucher=None)["success"]   # orders without a voucher go on


# V13: the seller can't use one at its own store, by account or by the store's phone
def test_v13_seller_own_store():
    refused("voucher_not_applicable", user="seller-user")


def test_v13_receiver_is_store_phone():
    refused("voucher_not_applicable", receiver_phone="+84901111111")


def test_voucher_of_another_account_refused():
    refused("voucher_not_applicable", user="someone-else")


# Layer 1 (QĐ-V6): a phone belongs to the first account that used a voucher with it
def test_layer1_phone_of_another_account():
    claims["+84902222222"] = "first-account"
    e = refused("voucher_phone_used", receiver_phone="0902 222 222")
    assert e.status_code == 409


def test_layer1_same_account_reuses_its_phone():
    place(receiver_phone="0902 222 222")
    place(receiver_phone="0902 222 222")
    assert len(created) == 2 and claims == {"+84902222222": "buyer"}


# V30 (BM1): an account locks at most paskulitan_voucher_count (5) phones; a phone it already has still works
def test_v30_phone_limit_per_account():
    claims.update({f"+8490000000{i}": "buyer" for i in range(5)})
    e = refused("voucher_phone_limit", receiver_phone="0902 222 222")
    assert e.status_code == 409 and "+84902222222" not in claims
    place(receiver_phone="0900 000 004")
    assert len(created) == 1


# V26 / TC-E2 (2e, QĐ-E4): pickup takes the profile phone; no phone at all -> 409 voucher_phone_required, no claim, no order
def test_v26_pickup_takes_profile_phone():
    place(method="pickup")
    assert claims == {"+84909000001": "buyer"} and created[0]["discount_amount"] == 20000


@pytest.mark.parametrize("method, profile_phone", [
    ("pickup", None),                 # pickup, no profile phone (the hole Jack closed 10/12)
    ("delivery", None),               # delivery through the API without receiver_phone (QA SPEC 2e #4)
    ("pickup", "12345"),              # a profile phone that is not a VN number counts as none
])
def test_e2_no_phone_refused(method, profile_phone):
    state["profile_phone"] = profile_phone
    assert refused("voucher_phone_required", method=method).status_code == 409
    assert claims == {} and created == []


def test_e2_delivery_receiver_phone_without_profile_phone():
    state["profile_phone"] = None
    place(receiver_phone="0902 222 222")
    assert claims == {"+84902222222": "buyer"} and len(created) == 1


def test_v26_pickup_profile_phone_of_another_account():
    state["profile_phone"] = "0903 333 333"
    claims["+84903333333"] = "first-account"
    refused("voucher_phone_used", method="pickup")


# V7 / V20 (the API side): the unique index refuses a second live order -> 409, no order
def test_voucher_in_use_409():
    state["insert_error"] = "Supabase error - create_order: {'code': '23505', 'message': 'duplicate key value violates unique constraint \"orders_voucher_live\"'}"
    assert refused("voucher_in_use").status_code == 409


def test_other_insert_error_is_not_voucher_in_use():
    state["insert_error"] = "Supabase error - create_order: timeout"
    with pytest.raises(Exception, match="timeout"):
        place()


# V23: wallet states read from the order + the day
@pytest.mark.parametrize("order, day, want", [
    (None, date(2026, 12, 13), "not_yet"), (None, date(2026, 12, 14), "ready"), (None, date(2027, 3, 1), "ready"),
    (None, date(2027, 3, 2), "expired"), ({"id": "o", "payment_status": "pending"}, date(2026, 12, 20), "on_hold"),
    ({"id": "o", "payment_status": "paid"}, date(2027, 3, 5), "used")])
def test_v23_states(order, day, want):
    s = vouchers.settings()
    assert vouchers.state({"order": order}, s, day) == want


def test_v23_wallet_api(api, monkeypatch):
    state["wallet"] = [{"id": "v1", "value_vnd": 20000, "order": None},
                       {"id": "v2", "value_vnd": 20000, "order": {"id": "o2", "payment_status": "paid"}}]
    monkeypatch.setattr(vouchers, "DAOCampaignRegistrations",
                        type("R", (), {"read": lambda self, c, u: {"activated_at": "2026-12-14T01:00:00+00:00"}}))
    body = api(vouchers.router, user="buyer").get("/vouchers").json()
    assert body["enabled"] and body["registered"] and body["activated"]
    assert (body["valid_from"], body["valid_until"], body["vnpay_min_amount_vnd"]) == ("2026-12-14", "2027-03-01", 10000)
    assert [(v["id"], v["state"], v["order_id"]) for v in body["vouchers"]] == [("v1", "ready", None), ("v2", "used", "o2")]


# Dates not announced (NO_DATE, or only one of the two set, QA 1b #7): read where the sign-up page reads them; no voucher works
@pytest.mark.parametrize("dates", [(20261214, 99991231), (99991231, 20270301), (20261214, 20261399)])
def test_dates_not_announced(api, monkeypatch, dates):
    monkeypatch.setitem(SETTINGS, "paskulitan_voucher_valid_from", dates[0])
    monkeypatch.setitem(SETTINGS, "paskulitan_voucher_valid_until", dates[1])
    state["wallet"] = [{"id": "v1", "value_vnd": 20000, "order": None}]
    monkeypatch.setattr(vouchers, "DAOCampaignRegistrations", type("R", (), {"read": lambda self, c, u: None}))
    body = api(vouchers.router, user="buyer").get("/vouchers").json()
    assert (body["valid_from"], body["valid_until"], body["vouchers"][0]["state"]) == (None, None, "not_yet")
    refused("voucher_not_applicable")
    assert vouchers.cancelled_voucher({"status": "cancelled", "voucher_id": VOUCHER}) == {"voucher_back": True, "voucher_valid_until": None}


# V25: the activation link (POST, no sign-in)
def test_v25_activate(api):
    client = api(vouchers.router, user=None)
    res = client.post("/vouchers/activate", json={"token": "good"})
    assert res.status_code == 200 and res.json() == {"activated": True, "email": "m***@gmail.com"}
    assert state["activated"] == (hashlib.sha256(b"good").hexdigest(), 5, 20000)   # only the hash leaves the API
    bad = client.post("/vouchers/activate", json={"token": "bad"})
    assert bad.status_code == 404 and bad.json()["detail"]["code"] == "invalid_token"
    assert client.get("/vouchers/activate?token=good").status_code == 405   # a mail scanner's GET activates nothing


# O screen: a cancelled order says whether its voucher came back
def test_cancelled_voucher_info():
    order = {"status": "cancelled", "voucher_id": VOUCHER}
    assert vouchers.cancelled_voucher(order) == {"voucher_back": True, "voucher_valid_until": "2027-03-01"}
    state["today"] = date(2027, 3, 2)
    assert vouchers.cancelled_voucher(order)["voucher_back"] is False
    assert vouchers.cancelled_voucher({"status": "done", "voucher_id": VOUCHER}) == {}



# TC-F13 (2f): admin took the voucher back after the cancel -> voucher_id null (FK set null), discount_amount kept
def test_f13_cancelled_order_whose_voucher_was_revoked(api, monkeypatch):
    row = {"id": "o1", "status": "cancelled", "voucher_id": None, "discount_amount": 20000, "subtotal": 100000,
           "delivery_fee": 25000, "total_amount": 105000}
    monkeypatch.setattr(orders, "DAOOrders", type("O", (), {"read_order_by_id": lambda self, order_id, user_id: dict(row)}))
    for name in ("cancel_after", "cancel_before", "confirm_by"):
        monkeypatch.setattr(orders, name, lambda order: None)
    monkeypatch.setattr(orders, "complaints_for_order", lambda order, user_id, role: {})
    res = api(orders.router, user="buyer").get("/orders/o1")
    assert res.status_code == 200
    order = res.json()["order"]
    assert "voucher_back" not in order and order["discount_amount"] == 20000


# V29: alert above the hourly limit, once an hour
def test_v29_alert_once_an_hour(monkeypatch):
    sent = []
    monkeypatch.setattr(zalo, "send", lambda kind, text: sent.append((kind, text)))
    monkeypatch.setattr(job, "_alerted_at", None)
    now = datetime(2026, 12, 14, 5, tzinfo=timezone.utc)
    state["recent"] = 3
    job.alert_voucher_orders(now)
    assert sent == []                                  # 3 is not above 3
    state["recent"] = 4
    job.alert_voucher_orders(now)
    job.alert_voucher_orders(now + timedelta(minutes=55))
    assert len(sent) == 1 and sent[0][0] == "ops" and "4 orders with a Paskulitan voucher" in sent[0][1]
    job.alert_voucher_orders(now + timedelta(minutes=61))
    assert len(sent) == 2


# V2 / V3: VNPay is checked against total_amount, which already has the discount
def test_v2_ipn_takes_the_discounted_total(fastapi_client, vnp_secret, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("ipn", Path(__file__).parent.parent / "integration" / "test_payments_ipn.py")
    ipn = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ipn)
    _FakeOrderDAO, _FakePaymentsDAO, _make_ipn_params = ipn._FakeOrderDAO, ipn._FakePaymentsDAO, ipn._make_ipn_params
    order_id = "abc12345-678a-4bcd-9012-345678901234"
    for amount, want in ((125000, "04"), (105000, "00")):
        order = _FakeOrderDAO({"id": order_id, "total_amount": 105000, "discount_amount": 20000,
                               "payment_status": "pending", "status": "pending"})
        monkeypatch.setattr("apis.payments.DAOOrders", lambda: order)
        monkeypatch.setattr("apis.payments.DAOPayments", lambda: _FakePaymentsDAO())
        res = fastapi_client.get("/payments/vnpay/ipn", params=_make_ipn_params(vnp_secret, order_id, amount_vnd=amount))
        assert res.json()["RspCode"] == want
        assert order.update_payment_status_called is (want == "00")


def test_v3_querydr_takes_the_discounted_total():
    now = datetime(2026, 12, 14, 5, tzinfo=timezone.utc)
    paid = {"vnp_ResponseCode": "00", "vnp_TransactionStatus": "00", "vnp_TransactionType": "01", "vnp_Amount": "10500000",
            "vnp_TxnRef": "x"}
    assert vnpay_query.classify(paid, Decimal("105000"), now - timedelta(minutes=20), now) == "paid"
    assert vnpay_query.classify(paid | {"vnp_Amount": "12500000"}, Decimal("105000"), now - timedelta(minutes=20), now) != "paid"


# V4: every cancel path refunds total_amount = what the buyer paid, not the full price
def test_v4_refund_is_what_was_paid(monkeypatch):
    import dao.dao_refunds as dao_refunds
    made = []
    monkeypatch.setattr(dao_refunds.DAORefunds, "__init__", lambda self: None)
    monkeypatch.setattr(dao_refunds.DAORefunds, "create_refund", lambda self, **kw: made.append(kw))
    dao_refunds.DAORefunds().create_refund_for_order(
        {"id": "o", "payment_status": "paid", "total_amount": 105000, "subtotal": 100000, "delivery_fee": 25000,
         "discount_amount": 20000}, "seller_cancel")
    assert made[0]["amount"] == 105000


# QĐ-V9: what each screen shows
def test_zalo_new_order_shows_the_voucher():
    order = {"id": "abcd1234-0000", "total_amount": 105000, "discount_amount": "20000.00",
             "seller_profiles": {"store_name": "Bếp A"}}
    assert "105.000 ₫ (voucher -20.000 ₫)" in zalo.new_order_text(order)
    assert "voucher" not in zalo.new_order_text(order | {"discount_amount": 0})


def test_v28_seller_reads_get_the_subtotal():
    """The seller's screens show subtotal + delivery_fee (frontend); total_amount stays what was paid, because the seller
    cancel path refunds the order it read (apis/sellers.py -> create_refund_for_order)."""
    from dao.dao_orders import DAOOrders
    src = Path(orders.__file__).parent.parent / "dao" / "dao_orders.py"
    text = src.read_text()
    assert "subtotal" in DAOOrders._SELLER_LIST_SELECT.split(",")[3]
    detail = text.split("def read_order_by_id_for_seller")[1].split(".execute()")[0]
    assert " subtotal," in detail and " total_amount," in detail


def test_moit_value_is_the_full_order(monkeypatch):
    from dao.dao_moit_report import DAOMoitReport

    class Q:
        def __getattr__(self, name):
            return lambda *a, **k: self

        def execute(self):
            return type("R", (), {"data": [{"subtotal": "100000.00", "delivery_fee": "25000"},
                                           {"subtotal": 50000, "delivery_fee": None}]})

    dao = DAOMoitReport.__new__(DAOMoitReport)
    dao._supabase_client = type("C", (), {"table": lambda self, name: Q()})()
    assert dao.sum_done_orders_value("2026-01-01") == 175000


# V16: every backend file that reads total_amount is one the spec decided about (QĐ-V1, QĐ-V9). A new reader must be
# checked against "total_amount = what VNPay takes" and added here.
def test_v16_total_amount_readers():
    src = Path(orders.__file__).parent.parent
    readers = {str(p.relative_to(src)) for p in src.rglob("*.py") if "total_amount" in p.read_text() and "sql" not in p.parts}
    assert readers == {"apis/payments.py", "apis/orders.py", "services/vnpay_query.py", "services/zalo.py",
                       "utils/pricing.py", "dao/dao_orders.py", "dao/dao_refunds.py"}
