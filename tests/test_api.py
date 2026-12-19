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
import boto3  # noqa: E402
from sardi import core, parser, proof  # noqa: E402

HANDLERS = {"/public": public_api, "/me": citizen_api, "/citizen": citizen_api,
            "/volunteer": volunteer_api, "/admin": admin_api}


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-2")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("MODEL_ID", "")
    monkeypatch.setenv("PROOF_BUCKET", "sardi-proof-test")
    monkeypatch.delenv("LOCAL_UPLOADS", raising=False)
    with mock_aws():
        core._ddb = None
        parser._bedrock = None
        proof._s3 = None
        create_tables()
        boto3.client("s3").create_bucket(Bucket="sardi-proof-test",
                                         CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"})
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


def upload_proof(user=CITIZEN, content_type="image/jpeg"):
    """What the browser does: ask for a ticket, then upload straight to S3."""
    code, ticket = call("POST", "/citizen/proof-upload", {"content_type": content_type, "size": 2048}, user)
    assert code == 200, ticket
    assert ticket["fields"]["Content-Type"] == content_type and ticket["key"].startswith("proofs/" + user["sub"])
    boto3.client("s3").put_object(Bucket="sardi-proof-test", Key=ticket["key"], Body=b"photo", ContentType=content_type)
    return ticket["key"]


def submit(body, user=CITIZEN, verify=True):
    """Signed-in report with one proof photo; by default a coordinator marks the proof genuine."""
    body = dict(body)
    if "proof" not in body:
        body["proof"] = [upload_proof(user)]
    code, case = call("POST", "/citizen/reports", body, user)
    if code == 201 and verify:
        assert call("POST", "/admin/cases/{id}/verify", {"genuine": True}, ADMIN, id=case["case_id"])[0] == 200
    return code, case


def report(text="teen log hain, kambal chahiye, Malviya Nagar", pin="302017", user=CITIZEN, verify=True):
    return submit({"text": text, "pin": pin}, user, verify)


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
    call("PUT", "/me", {"display_name": "Ravi", "role": "volunteer", "org": "Ravi NGO", "phone": "98000 00000"}, u)
    code, body = call("GET", "/volunteer/resources", user=u)
    assert code == 403 and "waiting for admin approval" in body["error"]
    _, vols = call("GET", "/admin/volunteers", user=ADMIN)
    assert vols[0]["status"] == "pending"
    call("POST", "/admin/volunteers/{id}/approve", user=ADMIN, id="vol-2")
    assert call("GET", "/volunteer/resources", user=u)[0] == 200


def test_rejected_volunteer_goes_back_to_citizen():
    u = who("vol-3")
    call("PUT", "/me", {"display_name": "X", "role": "volunteer", "org": "X", "phone": "9000000001"}, u)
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


def test_short_stock_is_sent_in_part_and_the_rest_waits():
    vol = make_volunteer()
    s = add_stock(vol, 5)
    _, a = report()
    _, b = report()
    assert a["status"] == b["status"] == "matched"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=a["case_id"])[0] == 200
    code, body = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=b["case_id"])
    assert code == 200 and body["quantity_used"] == 2 and body["short"] == 1  # 2 go now, 1 waits
    assert stock_of(s["resource_id"]) == 0
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    rest = [c for c in mine if c.get("waiting")]
    assert len(rest) == 1 and rest[0]["quantity"] == 1 and rest[0]["split_from"] == b["case_id"]
    assert rest[0]["status"] == "unmatched" and rest[0]["proof_status"] == "verified"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=rest[0]["case_id"])[0] == 409  # no stock
    assert call("POST", "/admin/cases/{id}/rematch", user=ADMIN, id=rest[0]["case_id"])[0] == 409
    add_stock(vol, 10, name="Demo Shelter Z")
    assert any("waiting" in i["title"].lower() for i in inbox(ADMIN)["items"])  # coordinators hear about new stock
    code, body = call("POST", "/admin/cases/{id}/rematch", user=ADMIN, id=rest[0]["case_id"])
    assert code == 200 and body["resource_name"] == "Demo Shelter Z"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=rest[0]["case_id"])[1]["quantity_used"] == 1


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
        call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=i))) for i in ids]
    [t.start() for t in threads]
    [t.join() for t in threads]
    used = sum(body.get("quantity_used", 0) for code, body in results if code == 200)
    assert all(code in (200, 409) for code, _ in results)
    left = stock_of(s["resource_id"])
    assert left >= 0 and used + left == 9  # never more given out than there was
    _, deliveries = call("GET", "/admin/deliveries", user=ADMIN)
    assert sum(int(d["quantity"]) for d in deliveries) == used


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
    assert submit({"text": ""})[0] == 400
    assert submit({"text": "kambal", "pin": "12"})[0] == 400
    assert call("PUT", "/me", {"display_name": ""}, CITIZEN)[0] == 400
    r = citizen_api.lambda_handler({"routeKey": "POST /citizen/reports", "body": "{bad",
                                    "requestContext": {"authorizer": {"jwt": {"claims": CITIZEN}}}}, None)
    assert r["statusCode"] == 400


def test_bedrock_result_is_used_and_failures_fall_back(monkeypatch):
    monkeypatch.setenv("MODEL_ID", "amazon.nova-lite-v1:0")

    class FakeBedrock:
        def converse(self, **kw):
            return {"output": {"message": {"content": [{"text":
                    'Sure! {"people": 4, "need": "blankets", "area": "Mansarovar", "pin": "302020"}'}]}}}

    monkeypatch.setattr(parser, "bedrock", lambda: FakeBedrock())
    add_stock(make_volunteer(), 8, pin="302020", name="Demo Shelter B")
    _, c = submit({"text": "char log, kambal, Mansarovar"})
    assert c["parsed_by"] == "bedrock" and c["people"] == 4 and c["status"] == "matched"

    class Broken:
        def converse(self, **kw):
            raise RuntimeError("AccessDenied")

    monkeypatch.setattr(parser, "bedrock", lambda: Broken())
    code, c = submit({"text": "teen log, kambal chahiye", "pin": "302020"})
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
    code, c = submit({"text": "4 log bhookhe hain", "pin": "302017"})
    assert c["need"] == "food" and c["quantity"] == 4 and c["resource_name"] == "Demo Kitchen"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=c["case_id"])[0] == 200
    assert stock_of(food["resource_id"]) == 6
    _, d = call("GET", "/volunteer/deliveries", user=vol)
    assert d[0]["need"] == "food" and d[0]["quantity"] == 4


def test_reporter_choice_overrides_ai_and_people_field():
    add_stock(make_volunteer(), 5, category="medicine", name="Demo Clinic")
    code, c = submit({"text": "aunty bimar hai", "pin": "302017",
                           "category": "medicine", "people": 2})
    assert code == 201 and c["need"] == "medicine" and c["quantity"] == 2 and c["status"] == "matched"
    assert submit({"text": "x", "category": "gold"})[0] == 400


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


# ----------------------------------------------------------------- login only + proof

def test_reporting_needs_login():
    assert call("POST", "/public/reports", {"text": "kambal chahiye", "pin": "302017"})[0] == 404  # route removed
    assert call("POST", "/citizen/reports", {"text": "kambal chahiye", "pin": "302017"})[0] == 401
    assert call("POST", "/citizen/proof-upload", {"content_type": "image/jpeg", "size": 10})[0] == 401


def test_report_needs_own_uploaded_proof():
    no_proof = call("POST", "/citizen/reports", {"text": "kambal chahiye", "pin": "302017"}, CITIZEN)
    assert no_proof[0] == 400 and "proof" in no_proof[1]["error"]
    someone_else = upload_proof(who("citizen-2"))
    assert submit({"text": "kambal chahiye", "pin": "302017", "proof": [someone_else]})[0] == 400
    never_uploaded = "proofs/citizen-1/not-there.jpg"
    assert submit({"text": "kambal chahiye", "pin": "302017", "proof": [never_uploaded]})[0] == 400
    assert submit({"text": "x", "pin": "302017", "proof": [upload_proof() for _ in range(4)]})[0] == 400
    code, c = submit({"text": "kambal chahiye", "pin": "302017", "proof": [upload_proof(), upload_proof(content_type="video/mp4")]},
                     verify=False)
    assert code == 201 and c["proof_status"] == "pending" and c["proof_count"] == 2


def test_upload_ticket_checks_type_and_size():
    assert call("POST", "/citizen/proof-upload", {"content_type": "application/pdf", "size": 10}, CITIZEN)[0] == 400
    assert call("POST", "/citizen/proof-upload", {"content_type": "image/png", "size": 9 * 1024 * 1024}, CITIZEN)[0] == 400
    code, t = call("POST", "/citizen/proof-upload", {"content_type": "video/mp4", "size": 20 * 1024 * 1024}, CITIZEN)
    assert code == 200 and t["url"].startswith("https://") and "policy" in t["fields"]


def test_approve_waits_for_genuine_proof_and_fake_is_rejected():
    add_stock(make_volunteer(), 20)
    _, c = report(verify=False)
    assert c["status"] == "matched"
    code, body = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=c["case_id"])
    assert code == 409 and "proof" in body["error"]
    assert call("GET", "/admin/cases/{id}/proof", user=CITIZEN, id=c["case_id"])[0] == 403
    code, p = call("GET", "/admin/cases/{id}/proof", user=ADMIN, id=c["case_id"])
    assert code == 200 and p["files"][0]["kind"] == "image" and p["files"][0]["url"].startswith("https://")
    assert call("POST", "/admin/cases/{id}/verify", {"genuine": True}, ADMIN, id=c["case_id"])[0] == 200
    assert call("POST", "/admin/cases/{id}/verify", {"genuine": False}, ADMIN, id=c["case_id"])[0] == 409
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=c["case_id"])[0] == 200

    _, fake = report(verify=False)
    assert call("POST", "/admin/cases/{id}/verify", {"genuine": False, "note": "stock photo"}, ADMIN,
                id=fake["case_id"])[0] == 200
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    rejected = next(x for x in mine if x["case_id"] == fake["case_id"])
    assert rejected["status"] == "rejected" and rejected["proof_status"] == "rejected"
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=fake["case_id"])[0] == 409
    assert stock_of(next(r["resource_id"] for r in call("GET", "/admin/resources", user=ADMIN)[1])) == 17


# ----------------------------------------------------------------- several things in one report + usernames

def test_one_report_can_ask_for_several_things():
    vol = make_volunteer()
    food = add_stock(vol, 10, name="Demo Kitchen", category="food")
    clothes = add_stock(vol, 10, name="Demo Wardrobe", category="warm_clothes")
    code, r = submit({"text": "3 log hain, bhookhe aur thand", "pin": "302017", "people": 3,
                      "categories": ["food", "warm_clothes", "medicine"]}, verify=False)
    assert code == 201 and len(r["items"]) == 3
    by_need = {c["need"]: c for c in r["items"]}
    assert by_need["food"]["status"] == "matched" and by_need["warm_clothes"]["status"] == "matched"
    assert by_need["medicine"]["status"] == "unmatched"  # no medicine stock: the rest still goes ahead
    assert len({c["group_id"] for c in r["items"]}) == 1 and all(c["group_size"] == 3 for c in r["items"])
    # one proof check covers the whole report
    assert call("POST", "/admin/cases/{id}/verify", {"genuine": True}, ADMIN, id=by_need["food"]["case_id"])[0] == 200
    for need in ("food", "warm_clothes"):
        assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=by_need[need]["case_id"])[0] == 200
    assert stock_of(food["resource_id"]) == 7 and stock_of(clothes["resource_id"]) == 7
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert sorted(c["status"] for c in mine) == ["approved", "approved", "unmatched"]
    assert all(c["proof_status"] == "verified" for c in mine)


def test_fake_proof_closes_every_item_of_the_report():
    add_stock(make_volunteer(), 10, category="food")
    _, r = submit({"text": "khana aur kambal", "pin": "302017", "categories": ["food", "blankets"]}, verify=False)
    assert call("POST", "/admin/cases/{id}/verify", {"genuine": False}, ADMIN, id=r["items"][1]["case_id"])[0] == 200
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert [c["status"] for c in mine] == ["rejected", "rejected"]


def test_report_categories_are_checked():
    assert submit({"text": "x", "pin": "302017", "categories": ["food", "gold"]})[0] == 400
    assert submit({"text": "x", "pin": "302017", "categories": "food"})[0] == 400
    assert submit({"text": "x", "pin": "302017", "categories": ["food", "blankets", "medicine", "shelter", "hygiene"]})[0] == 400
    code, r = submit({"text": "x", "pin": "302017", "categories": ["food", "food"]})
    assert code == 201 and len(r["items"]) == 1


def test_username_from_cognito_is_kept():
    u = who("user-9", "neha@demo.in")
    u["cognito:username"] = "neha_jaipur"
    me = call("GET", "/me", user=u)[1]
    assert me["username"] == "neha_jaipur" and me["display_name"] == "neha_jaipur"
    assert call("GET", "/me", user=who("user-10", "x@demo.in"))[1]["username"] == ""


# ----------------------------------------------------------------- v6: exact amounts, tracking, inbox, Santas

def inbox(user):
    code, out = call("GET", "/me/notifications", user=user)
    assert code == 200, out
    return out


def test_reporter_sets_exact_amount_per_item_and_contact():
    vol = make_volunteer()
    food = add_stock(vol, 20, category="food")
    blankets = add_stock(vol, 20, category="blankets")
    code, r = submit({"text": "teen log thand me hain", "pin": "302017", "people": 3, "contact": "98290 12345",
                      "lat": "26.85", "lng": "75.81",
                      "items": [{"category": "food", "quantity": 6}, {"category": "blankets", "quantity": 2}]})
    assert code == 201
    by_need = {c["need"]: c for c in r["items"]}
    assert by_need["food"]["quantity"] == 6 and by_need["blankets"]["quantity"] == 2
    assert r["area"] == ""  # the cold words are not taken for a place name any more
    assert call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=by_need["food"]["case_id"])[0] == 200
    assert stock_of(food["resource_id"]) == 14 and stock_of(blankets["resource_id"]) == 20
    _, deliveries = call("GET", "/volunteer/deliveries", user=vol)
    assert deliveries[0]["contact"] == "9829012345" and deliveries[0]["lat"] == "26.85000"
    assert deliveries[0]["volunteer_name"] == "Asha"
    bad = call("POST", "/citizen/reports", {"text": "x", "proof": [upload_proof()],
                                            "items": [{"category": "food", "quantity": 0}]}, CITIZEN)
    assert bad[0] == 400


def test_nothing_ticked_uses_every_need_in_the_words():
    code, r = submit({"text": "teen log hain, khana aur kambal chahiye", "pin": "302017"}, verify=False)
    assert code == 201 and sorted(c["need"] for c in r["items"]) == ["blankets", "food"]


def test_delivery_steps_live_location_and_notifications():
    vol = make_volunteer()
    add_stock(vol, 20)
    _, case = submit({"text": "do log thand me", "pin": "302017", "people": 2, "lat": "26.85", "lng": "75.81",
                      "items": [{"category": "blankets", "quantity": 2}]})
    _, out = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=case["case_id"])
    did = out["delivery_id"]
    # location only once the things are picked up, and steps only move forward
    assert call("POST", "/volunteer/deliveries/{id}/location", {"lat": 26.9, "lng": 75.8}, vol, id=did)[0] == 409
    assert call("POST", "/volunteer/deliveries/{id}/status", {"status": "picked_up"}, vol, id=did)[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/status", {"status": "picked_up"}, vol, id=did)[0] == 409
    code, step = call("POST", "/volunteer/deliveries/{id}/status", {"status": "on_the_way", "eta_minutes": 15}, vol, id=did)
    assert code == 200 and step["eta_at"]
    assert call("POST", "/volunteer/deliveries/{id}/location", {"lat": 26.9, "lng": 75.8}, vol, id=did)[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/location", {"lat": 26.88, "lng": 75.81}, vol, id=did)[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/status", {"status": "picked_up"}, make_volunteer("v2"), id=did)[0] == 404
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    c = mine[0]
    assert c["status"] == "on_the_way" and c["volunteer_name"] == "Asha" and c["eta_at"] == step["eta_at"]
    assert c["tracker"]["lat"] == "26.88000" and c["tracker_start"]["lat"] == "26.90000"
    assert call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=did)[0] == 200
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert [h["status"] for h in mine[0]["history"]] == ["reported", "matched", "approved", "picked_up",
                                                         "on_the_way", "delivered"]
    assert "tracker" not in mine[0] and "tracker_start" not in mine[0]  # position is forgotten after delivery
    box = inbox(CITIZEN)
    titles = " | ".join(i["title"] for i in box["items"])
    for words in ("on the board", "proof was checked", "Approved: Asha", "picked up", "on the way", "delivered"):
        assert words in titles, titles
    assert box["unread"] == len(box["items"])
    assert call("POST", "/me/notifications/read", user=CITIZEN)[0] == 200
    assert inbox(CITIZEN)["unread"] == 0
    assert any("New trip" in i["title"] for i in inbox(vol)["items"])
    assert any("New report" in i["title"] for i in inbox(ADMIN)["items"])


def test_cancel_is_refused_once_on_the_way():
    vol = make_volunteer()
    add_stock(vol, 20)
    _, case = report()
    _, out = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=case["case_id"])
    call("POST", "/volunteer/deliveries/{id}/status", {"status": "on_the_way"}, vol, id=out["delivery_id"])
    assert call("POST", "/citizen/reports/{id}/cancel", user=CITIZEN, id=case["case_id"])[0] == 409


def test_people_helped_counts_each_report_once_and_santas_show_only_chosen_faces():
    vol = make_volunteer()
    add_stock(vol, 20, category="food")
    add_stock(vol, 20, category="blankets")
    _, r = submit({"text": "x", "pin": "302017", "people": 3, "categories": ["food", "blankets"]})
    for c in r["items"]:
        _, out = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=c["case_id"])
        call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=out["delivery_id"])
    _, stats = call("GET", "/public/stats")
    assert stats["people_helped"] == 3 and stats["items_delivered"] == 6
    assert len(stats["santas"]) == 2 and stats["santas"][0]["name"] == "A Santa" and stats["santas"][0]["face"] == ""
    assert "case_id" not in stats["santas"][0] and "volunteer_id" not in stats["santas"][0]
    # the volunteer adds their own photo and chooses to show it
    code, ticket = call("POST", "/citizen/proof-upload", {"content_type": "image/png", "size": 1000, "kind": "avatar"}, vol)
    assert code == 200 and ticket["key"].startswith("avatars/vol-1/")
    boto3.client("s3").put_object(Bucket="sardi-proof-test", Key=ticket["key"], Body=b"png", ContentType="image/png")
    code, me = call("PUT", "/me", {"display_name": "Asha", "avatar_key": ticket["key"], "show_face": True}, vol)
    assert code == 200 and me["show_face"] is True and me["avatar_url"]
    _, stats = call("GET", "/public/stats")
    assert "avatars/vol-1/" in stats["santas"][0]["face"] and stats["santas"][0]["name"] == "Asha"
    # citizens cannot upload avatars, and nobody can use someone else's photo
    assert call("POST", "/citizen/proof-upload", {"content_type": "image/png", "size": 10, "kind": "avatar"}, CITIZEN)[0] == 403
    assert call("PUT", "/me", {"display_name": "B", "avatar_key": ticket["key"]}, make_volunteer("v3"))[0] == 400


@pytest.mark.parametrize("text,area", [
    ("teen log thand me hain, khana aur kambal chahiye", ""),
    ("5 bachche thand me bahar so rahe hain, Mansarovar", "Mansarovar"),
    ("ek budhe baba ko garam kapde chahiye, Vaishali Nagar", "Vaishali Nagar"),
])
def test_area_is_not_made_of_cold_words(text, area):
    assert parser.keyword_parse(text)["area"] == area


# ----------------------------------------------------------------- v7: one decision per report

def decide(report_id, send=(), decline=(), note="", user=ADMIN, reason="other"):
    return call("POST", "/admin/reports/{id}/decide", {"send": list(send), "decline": list(decline), "note": note,
                                                       "reasons": {i: reason for i in decline}}, user, id=report_id)


def test_big_need_is_split_over_two_ngos_and_the_rest_waits():
    ngo1, ngo2 = make_volunteer("ngo-1"), make_volunteer("ngo-2")
    s1 = add_stock(ngo1, 5, name="NGO1")
    s2 = add_stock(ngo2, 7, name="NGO2")
    _, r = submit({"text": "20 log thand me hain", "pin": "302017", "people": 20,
                   "items": [{"category": "blankets", "quantity": 20}]})
    _, board = call("GET", "/admin/cases", user=ADMIN)
    open_case = next(c for c in board if c["case_id"] == r["case_id"])
    assert [p["take"] for p in open_case["plan"]] == [7, 5] and open_case["short"] == 8  # live preview
    code, out = decide(r["group_id"], send=[r["case_id"]])
    assert code == 200, out
    item = out["items"][0]
    assert item["sent"] == 12 and item["short"] == 8 and len(out["deliveries"]) == 2
    assert stock_of(s1["resource_id"]) == 0 and stock_of(s2["resource_id"]) == 0
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert sorted((c["status"], c["quantity"]) for c in mine) == [("approved", 5), ("approved", 7), ("unmatched", 8)]
    assert next(c for c in mine if c["case_id"] == r["case_id"])["quantity_asked"] == 20
    titles = [i["title"] + " " + i["body"] for i in inbox(CITIZEN)["items"]]
    assert any("12 of 20 blankets" in t and "8 blankets are not available" in t and "NGO1" in t for t in titles), titles
    assert any("New trip: 5 blankets" in i["title"] for i in inbox(ngo1)["items"])
    assert any("New trip: 7 blankets" in i["title"] for i in inbox(ngo2)["items"])


def test_tick_and_cross_items_one_trip_per_volunteer_and_a_message_each():
    vol = make_volunteer()
    add_stock(vol, 20, category="food", name="Rasoi")
    add_stock(vol, 20, category="blankets", name="Rasoi")
    _, r = submit({"text": "6 log hain, khana kambal dawai chahiye", "pin": "302017", "people": 6,
                   "items": [{"category": "food", "quantity": 6}, {"category": "blankets", "quantity": 6},
                             {"category": "medicine", "quantity": 1}, {"category": "hygiene", "quantity": 2}]})
    ids = {c["need"]: c["case_id"] for c in r["items"]}
    assert decide(r["group_id"], send=[ids["food"]], decline=[ids["food"]])[0] == 400
    code, out = decide(r["group_id"], send=[ids["food"], ids["blankets"], ids["medicine"]],
                       decline=[ids["hygiene"]], note="Hygiene kits only on Sundays")
    assert code == 200, out
    assert len(out["deliveries"]) == 1  # food and blankets from the same volunteer: one trip
    _, trips = call("GET", "/volunteer/deliveries", user=vol)
    assert len(trips) == 1 and sorted(i["need"] for i in trips[0]["items"]) == ["blankets", "food"]
    did = trips[0]["delivery_id"]
    assert call("POST", "/volunteer/deliveries/{id}/status", {"status": "picked_up"}, vol, id=did)[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/status", {"status": "on_the_way"}, vol, id=did)[0] == 200
    assert call("POST", "/volunteer/deliveries/{id}/location", {"lat": 26.9, "lng": 75.8}, vol, id=did)[0] == 200
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    status = {c["need"]: c for c in mine}
    assert status["food"]["status"] == status["blankets"]["status"] == "on_the_way"
    assert status["food"]["tracker"] and status["blankets"]["tracker"]
    assert status["medicine"]["status"] == "unmatched" and status["medicine"]["waiting"] is True
    assert status["hygiene"]["status"] == "declined" and status["hygiene"]["decline_note"].startswith("Hygiene")
    assert call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=did)[0] == 200
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert {c["need"]: c["status"] for c in mine}["blankets"] == "delivered"
    titles = " | ".join(i["title"] for i in inbox(CITIZEN)["items"])
    for words in ("Approved: Asha will bring 6 meals", "Approved: Asha will bring 6 blankets",
                  "Medicine: no stock nearby yet", "Hygiene kit: not sent (see note)", "6 meals + 6 blankets"):
        assert words in titles, titles
    assert decide(r["group_id"], decline=[ids["food"]], reason="duplicate")[0] == 409  # already decided


def test_decide_needs_genuine_proof_and_items_of_that_report():
    add_stock(make_volunteer(), 20)
    _, r = submit({"text": "teen log", "pin": "302017", "items": [{"category": "blankets", "quantity": 3}]},
                  verify=False)
    assert decide(r["group_id"], send=[r["case_id"]])[0] == 409
    assert decide(r["group_id"], send=["someone-else"])[0] == 404
    assert decide(r["group_id"])[0] == 400
    assert decide(r["group_id"], send=[r["case_id"]], user=CITIZEN)[0] == 403
    assert decide(r["group_id"], decline=[r["case_id"]], reason="")[0] == 400  # a reason is required
    assert decide(r["group_id"], decline=[r["case_id"]], reason="other")[0] == 400  # Other needs a note
    assert decide(r["group_id"], decline=[r["case_id"]], reason="duplicate")[0] == 200  # declining needs no proof
    _, mine = call("GET", "/citizen/reports", user=CITIZEN)
    assert mine[0]["decline_reason"] == "duplicate" and mine[0]["declined_at"]
    assert any("not sent (reported twice)" in i["title"] and "already on the board" in i["body"]
               for i in inbox(CITIZEN)["items"])


def test_phone_must_be_ten_digits():
    for bad in ("12345", "98290 1234", "1234567890", "98290-123456"):
        code, out = submit({"text": "teen log", "pin": "302017", "contact": bad}, verify=False)
        assert code == 400 and "10 digits" in out["error"], bad
    code, out = submit({"text": "teen log", "pin": "302017", "contact": "+91 98290-12345"}, verify=False)
    assert code == 201 and out["contact"] == "9829012345"
    u = who("vol-9")
    assert call("PUT", "/me", {"display_name": "R", "role": "volunteer", "org": "R", "phone": "555"}, u)[0] == 400


def test_description_is_checked_against_the_counts():
    _, r = submit({"text": "8 log hain, 5 kambal aur khana chahiye", "pin": "302017", "people": 3,
                   "items": [{"category": "blankets", "quantity": 20}]}, verify=False)
    _, board = call("GET", "/admin/cases", user=ADMIN)
    checks = " | ".join(next(c for c in board if c["case_id"] == r["case_id"])["checks"])
    assert "says 8 people, form says 3" in checks
    assert "asks for 5 blankets, form says 20" in checks
    assert "more than usually needed" in checks
    assert "also mentions food" in checks
    _, ok = submit({"text": "teen log hain, 3 kambal chahiye", "pin": "302017", "people": 3,
                    "items": [{"category": "blankets", "quantity": 3}]}, verify=False)
    assert "checks" not in next(c for c in call("GET", "/admin/cases", user=ADMIN)[1] if c["case_id"] == ok["case_id"])


def test_keyword_parser_reads_amounts():
    p = parser.keyword_parse("8 log hain, 5 kambal aur 8 khane ke packet chahiye")
    assert p["people"] == 8 and p["amounts"] == {"blankets": 5, "food": 8}
    assert parser.keyword_parse("20 kambal chahiye, 12 log hain")["people"] == 12


def test_whos_helping_board_lists_only_groups_that_opt_in():
    vol, other = make_volunteer(), make_volunteer("vol-quiet")
    add_stock(vol, 20, category="food", name="Parkhi Kitchen")
    add_stock(other, 20, category="blankets", name="Quiet NGO")
    assert call("GET", "/public/stats")[1]["helping"] == []
    assert call("PUT", "/me", {"display_name": "Asha", "show_org": True}, vol)[1]["show_org"] is True
    _, r = submit({"text": "teen log", "pin": "302017", "items": [{"category": "food", "quantity": 3}]})
    _, out = call("POST", "/admin/cases/{id}/approve", user=ADMIN, id=r["case_id"])
    call("POST", "/volunteer/deliveries/{id}/delivered", user=vol, id=out["delivery_id"])
    board = call("GET", "/public/stats")[1]["helping"]
    assert len(board) == 1 and board[0]["name"] == "Demo Shelter" and board[0]["given"] == {"food": 3}
    assert board[0]["on_shelf"] == 17 and "user_id" not in board[0]
