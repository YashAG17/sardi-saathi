"""Run with:  pip install -r requirements-dev.txt && pytest -q
Uses moto (a fake AWS on your laptop), so the tests cost nothing."""
import json
import os
import sys
import threading

import pytest
from moto import mock_aws

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "backend"))
sys.path.insert(0, os.path.join(ROOT, "local"))

import admin_api  # noqa: E402
import citizen_api  # noqa: E402
import public_api  # noqa: E402
import volunteer_api  # noqa: E402
from fake_aws import create_tables  # noqa: E402
from sardi import core, parser  # noqa: E402

HANDLERS = {"/public": public_api, "/me": citizen_api, "/citizen": citizen_api,
            "/volunteer": volunteer_api, "/admin": admin_api}


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("MODEL_ID", "")
    with mock_aws():
        core._ddb = None
        parser._bedrock = None
        create_tables()
        yield


def who(sub, email=None, groups=None):
    c = {"sub": sub, "email": email or sub + "@demo.in"}
    if groups:
        c["cognito:groups"] = "[" + " ".join(groups) + "]"
    return c


ADMIN = who("admin-1", groups=["admin"])
CITIZEN = who("citizen-1")


def call(method, route, body=None, user=None, id=None):
    prefix = "/" + route.split("/")[1]
    event = {"routeKey": method + " " + route, "body": json.dumps(body) if body is not None else None}
    if id:
        event["pathParameters"] = {"id": id}
    if user:
        event["requestContext"] = {"authorizer": {"jwt": {"claims": user}}}
    r = HANDLERS[prefix].lambda_handler(event, None)
    return r["statusCode"], json.loads(r["body"])


def make_volunteer(sub="vol-1"):
    u = who(sub)
    assert call("PUT", "/me", {"display_name": "Asha", "role": "volunteer", "org": "Demo Shelter",
                               "phone": "9999999999", "pin": "302017"}, u)[1]["status"] == "pending"
    assert call("POST", "/admin/volunteers/{id}/approve", user=ADMIN, id=sub)[0] == 200
    return u


def add_stock(vol, quantity=20, pin="302017", name="Demo Shelter A", category="blankets"):
    code, item = call("POST", "/volunteer/resources", {"name": name, "area": "Malviya Nagar", "pin": pin,
                                                       "quantity": quantity, "category": category}, vol)
    assert code == 201, item
    return item


def report(text="teen log hain, kambal chahiye, Malviya Nagar", pin="302017", user=None):
    if user:
        return call("POST", "/citizen/reports", {"text": text, "pin": pin}, user)
    return call("POST", "/public/reports", {"text": text, "pin": pin})


def stock_of(resource_id):
    _, items = call("GET", "/admin/resources", user=ADMIN)
    return next(r["quantity"] for r in items if r["resource_id"] == resource_id)


# ----------------------------------------------------------------- roles and portals

def test_first_sign_in_creates_citizen_and_admin_group_makes_admin():
    assert call("GET", "/me", user=CITIZEN)[1]["role"] == "citizen"
    assert call("GET", "/me", user=ADMIN)[1]["role"] == "admin"


def test_portals_are_locked_to_their_role():
    assert call("GET", "/admin/cases")[0] == 401                     # not signed in
    assert call("GET", "/admin/cases", user=CITIZEN)[0] == 403       # wrong role
    assert call("GET", "/volunteer/resources", user=CITIZEN)[0] == 403
    assert call("GET", "/admin/cases", user=ADMIN)[0] == 200


def test_volunteer_must_be_approved_by_admin():
    u = who("vol-2")
    call("PUT", "/me", {"display_name": "Ravi", "role": "volunteer", "org": "Ravi NGO", "phone": "98"}, u)
    code, body = call("GET", "/volunteer/resources", user=u)
    assert code == 403 and "waiting for admin approval" in body["error"]
    _, vols = call("GET", "/admin/volunteers", user=ADMIN)
    assert vols[0]["status"] == "pending"
    call("POST", "/admin/volunteers/{id}/approve", user=ADMIN, id="vol-2")
    assert call("GET", "/volunteer/resources", user=u)[0] == 200


def test_rejected_volunteer_goes_back_to_citizen():
    u = who("vol-3")
    call("PUT", "/me", {"display_name": "X", "role": "volunteer", "org": "X", "phone": "1"}, u)
    call("POST", "/admin/volunteers/{id}/reject", user=ADMIN, id="vol-3")
    me = call("GET", "/me", user=u)[1]
    assert me["role"] == "citizen" and me["status"] == "active"
    assert report(user=u)[0] == 201


def test_volunteer_cannot_edit_someone_elses_stock():
    a, b = make_volunteer("vol-a"), make_volunteer("vol-b")
    item = add_stock(a)
    assert call("PUT", "/volunteer/resources/{id}", {"quantity": 0}, b, id=item["resource_id"])[0] == 404
    assert call("PUT", "/volunteer/resources/{id}", {"quantity": 7}, a, id=item["resource_id"])[1]["quantity"] == 7


# ----------------------------------------------------------------- the main flow

def test_full_flow_report_approve_deliver_and_citizen_sees_it():
    vol = make_volunteer()
    s = add_stock(vol, 20)
    code, case = report(user=CITIZEN)
    assert code == 201 and case["status"] == "matched" and case["resource_name"] == "Demo Shelter A"

    code, out = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=case["case_id"])
    assert code == 200 and stock_of(s["resource_id"]) == 17

    _, deliveries = call("GET", "/volunteer/deliveries", user=vol)
    assert len(deliveries) == 1 and deliveries[0]["quantity"] == 3
    other = make_volunteer("vol-other")
    assert call("POST", "/volunteer/deliveries/{id}/delivered", user=other, id=out["delivery_id"])[0] == 404
    assert call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=out["delivery_id"])[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=out["delivery_id"])[0] == 409

    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert mine[0]["status"] == "delivered"
    assert [h["status"] for h in mine[0]["history"]] == ["reported", "matched", "approved", "delivered"]
    assert "volunteer_id" not in mine[0]  # citizens never see volunteer ids


def test_second_approval_of_same_case_is_refused():
    add_stock(make_volunteer(), 20)
    _, case = report()
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=case["case_id"])[0] == 200
    code, body = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=case["case_id"])
    assert code == 409 and "already approved" in body["error"]


def test_two_cases_cannot_oversell_and_rematch_finds_new_stock():
    vol = make_volunteer()
    s = add_stock(vol, 5)
    _, a = report()
    _, b = report()
    assert a["status"] == b["status"] == "matched"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=a["case_id"])[0] == 200
    code, body = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=b["case_id"])
    assert code == 409 and "Not enough blankets" in body["error"]
    assert stock_of(s["resource_id"]) == 2
    assert call("POST", "/admin/cases/{id}/rematch", user=ADMIN, id=b["case_id"])[0] == 409
    add_stock(vol, 10, name="Demo Shelter Z")
    code, body = call("POST", "/admin/cases/{id}/rematch", user=ADMIN, id=b["case_id"])
    assert code == 200 and body["resource_name"] == "Demo Shelter Z"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=b["case_id"])[0] == 200


def test_parallel_approvals_never_go_negative(monkeypatch):
    # Real DynamoDB runs each transaction atomically. moto (the fake) does not lock across
    # threads, so we give it the same guarantee; our code's conditions do the rest.
    from moto.dynamodb.models import DynamoDBBackend
    lock, original = threading.Lock(), DynamoDBBackend.transact_write_items

    def atomic(self, *args, **kwargs):
        with lock:
            return original(self, *args, **kwargs)
    monkeypatch.setattr(DynamoDBBackend, "transact_write_items", atomic)
    s = add_stock(make_volunteer(), 9)
    ids = [report()[1]["case_id"] for _ in range(6)]  # 6 x 3 people = 18 > 9
    results = []
    threads = [threading.Thread(target=lambda i=i: results.append(
        call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=i)[0])) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [200, 200, 200, 409, 409, 409]
    assert stock_of(s["resource_id"]) == 0


def test_paused_stock_is_not_matched():
    vol = make_volunteer()
    s = add_stock(vol, 20)
    call("PUT", "/volunteer/resources/{id}", {"active": False}, vol, id=s["resource_id"])
    assert report()[1]["status"] == "unmatched"


def test_citizen_can_cancel_only_before_approval():
    add_stock(make_volunteer(), 20)
    _, a = report(user=CITIZEN)
    _, b = report(user=CITIZEN)
    assert call("POST", "/citizen/reports/{id}/cancel", user=CITIZEN, id=a["case_id"])[0] == 200
    call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=b["case_id"])
    assert call("POST", "/citizen/reports/{id}/cancel", user=CITIZEN, id=b["case_id"])[0] == 409
    assert call("POST", "/citizen/reports/{id}/cancel", user=who("stranger"), id=b["case_id"])[0] == 404


def test_public_stats_and_validation():
    add_stock(make_volunteer(), 20)
    report()
    code, st = call("GET", "/public/stats")
    assert code == 200 and st["items_available"] == 20 and st["stock_by_category"]["blankets"] == 20 and st["open_cases"] == 1
    assert call("POST", "/public/reports", {"text": ""})[0] == 400
    assert call("POST", "/public/reports", {"text": "kambal", "pin": "12"})[0] == 400
    assert call("PUT", "/me", {"display_name": ""}, CITIZEN)[0] == 400
    r = public_api.lambda_handler({"routeKey": "POST /public/reports", "body": "{bad"}, None)
    assert r["statusCode"] == 400


def test_bedrock_result_is_used_and_failures_fall_back(monkeypatch):
    monkeypatch.setenv("MODEL_ID", "amazon.nova-lite-v1:0")

    class FakeBedrock:
        def converse(self, **kw):
            return {"output": {"message": {"content": [{"text":
                    'Sure! {"people": 4, "need": "blankets", "area": "Mansarovar", "pin": "302020"}'}]}}}

    monkeypatch.setattr(parser, "bedrock", lambda: FakeBedrock())
    add_stock(make_volunteer(), 8, pin="302020", name="Demo Shelter B")
    _, c = call("POST", "/public/reports", {"text": "char log, kambal, Mansarovar"})
    assert c["parsed_by"] == "bedrock" and c["people"] == 4 and c["status"] == "matched"

    class Broken:
        def converse(self, **kw):
            raise RuntimeError("AccessDenied")

    monkeypatch.setattr(parser, "bedrock", lambda: Broken())
    code, c = call("POST", "/public/reports", {"text": "teen log, kambal chahiye", "pin": "302020"})
    assert code == 201 and c["parsed_by"] == "keywords" and c["status"] == "matched"


@pytest.mark.parametrize("text,people,need", [
    ("teen log hain, kambal chahiye, Malviya Nagar Jaipur 302017", 3, "blankets"),
    ("5 bachche thand me bahar so rahe hain, Mansarovar", 5, "blankets"),
    ("Need blankets for 10 homeless people near Sindhi Camp", 10, "blankets"),
    ("ek budhe baba ko garam kapde chahiye", 1, "warm_clothes"),
    ("4 log bhookhe hain, khana chahiye", 4, "food"),
    ("ek aunty ko bukhar hai dawai chahiye", 1, "medicine"),
    ("kuch logon ko raat ko rehne ki jagah chahiye, C-Scheme", 0, "shelter"),
    ("hello", 0, "other"),
])
def test_keyword_parser(text, people, need):
    p = parser.keyword_parse(text)
    assert (p["people"], p["need"]) == (people, need)


# ----------------------------------------------------------------- categories

def test_matching_is_per_category():
    vol = make_volunteer()
    add_stock(vol, 50, category="blankets")
    food = add_stock(vol, 10, name="Demo Kitchen", category="food")
    code, c = call("POST", "/public/reports", {"text": "4 log bhookhe hain", "pin": "302017"})
    assert c["need"] == "food" and c["quantity"] == 4 and c["resource_name"] == "Demo Kitchen"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=c["case_id"])[0] == 200
    assert stock_of(food["resource_id"]) == 6
    _, d = call("GET", "/volunteer/deliveries", user=vol)
    assert d[0]["need"] == "food" and d[0]["quantity"] == 4


def test_reporter_choice_overrides_ai_and_people_field():
    add_stock(make_volunteer(), 5, category="medicine", name="Demo Clinic")
    code, c = call("POST", "/public/reports", {"text": "aunty bimar hai", "pin": "302017",
                                               "category": "medicine", "people": 2})
    assert code == 201 and c["need"] == "medicine" and c["quantity"] == 2 and c["status"] == "matched"
    assert call("POST", "/public/reports", {"text": "x", "category": "gold"})[0] == 400


def test_admin_can_fix_category_and_it_rematches():
    add_stock(make_volunteer(), 10, category="warm_clothes", name="Demo Wardrobe")
    _, c = report()  # AI says blankets, no blanket stock
    assert c["status"] == "unmatched"
    code, out = call("POST", "/admin/cases/{id}/category", {"category": "warm_clothes"}, ADMIN, id=c["case_id"])
    assert code == 200 and out["status"] == "matched" and out["resource_name"] == "Demo Wardrobe"


def test_stock_needs_a_valid_category():
    vol = make_volunteer()
    code, _ = call("POST", "/volunteer/resources", {"name": "X", "pin": "302017", "quantity": 3}, vol)
    assert code == 400
