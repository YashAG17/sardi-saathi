"""ADMIN portal Lambda: overview, check proof, approve matches (atomic), re-match, approve volunteers.

Admins are people in the Cognito group "admin" (added with scripts/make_admin.sh).
"""
from botocore.exceptions import ClientError

from sardi.cases import find_stock
from sardi.categories import CATEGORIES, amount, label, unit
from sardi.proof import view_links
from sardi.core import (ApiError, cancellation_codes, get_user, integer, newest_first, notify, now,
                        require_role, router, scan_all, table)

ON_THE_WAY = ("approved", "picked_up", "on_the_way")


def people_helped(cases):
    """Head count of people whose request was approved or delivered. A report asking for food AND
    blankets for 3 people is still 3 people, so each report (group) is counted once."""
    seen = {}
    for c in cases:
        if c.get("status") in ON_THE_WAY + ("delivered",):
            seen[c.get("group_id") or c["case_id"]] = int(c.get("people") or 0)
    return sum(seen.values())


def overview(event, body, params):
    require_role(event, "admin")
    cases = scan_all(table("cases"))
    resources = scan_all(table("resources"))
    users = scan_all(table("users"), ProjectionExpression="#r, #s",
                     ExpressionAttributeNames={"#r": "role", "#s": "status"})
    by_status = {}
    for c in cases:
        by_status[c["status"]] = by_status.get(c["status"], 0) + 1
    return 200, {
        "cases_by_status": by_status,
        "items_available": sum(int(r["quantity"]) for r in resources if r.get("active")),
        "people_helped": people_helped(cases),
        "volunteers_active": sum(1 for u in users if u.get("role") == "volunteer" and u.get("status") == "active"),
        "volunteers_pending": sum(1 for u in users if u.get("role") == "volunteer" and u.get("status") == "pending"),
        "citizens": sum(1 for u in users if u.get("role") == "citizen"),
        "proof_to_check": sum(1 for c in cases if c.get("proof_status") == "pending"
                              and c["status"] in ("unmatched", "matched")),
    }


def list_cases(event, body, params):
    require_role(event, "admin")
    return 200, newest_first(scan_all(table("cases")))


def list_resources(event, body, params):
    require_role(event, "admin")
    return 200, sorted(scan_all(table("resources")), key=lambda r: r.get("name", ""))


def list_deliveries(event, body, params):
    require_role(event, "admin")
    return 200, newest_first(scan_all(table("deliveries")))


def list_volunteers(event, body, params):
    require_role(event, "admin")
    vols = [u for u in scan_all(table("users")) if u.get("role") == "volunteer" or u.get("volunteer_request")]
    return 200, sorted(vols, key=lambda u: (u.get("status") != "pending", u.get("display_name", "")))


def approve_case(event, body, params):
    """THE key operation. Three writes in one DynamoDB transaction - all happen or none:
      1. case goes matched -> approved          (only if still 'matched': no double approval)
      2. the stock line drops by the quantity     (only if enough remain: no overselling)
      3. a delivery is created for the volunteer (only once per case)
    """
    require_role(event, "admin")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case:
        raise ApiError(404, "No such case")
    if case["status"] in ON_THE_WAY + ("delivered",):
        raise ApiError(409, "This case was already approved by someone else")
    if case["status"] != "matched":
        raise ApiError(409, "This case has no matched stock yet. Try Re-match.")
    if case.get("proof_status") != "verified":
        raise ApiError(409, "Look at the proof and mark it genuine before sending anything")
    n, t = int(case["quantity"]), now()
    volunteer = get_user(case["volunteer_id"]) or {}
    vname = (volunteer.get("display_name") or "A volunteer")[:40]
    delivery = {"delivery_id": "d-" + case["case_id"], "case_id": case["case_id"],
                "volunteer_id": case["volunteer_id"], "volunteer_name": vname, "resource_id": case["resource_id"],
                "resource_name": case.get("resource_name", ""), "quantity": n, "need": case["need"],
                "area": case.get("area", ""), "pin": case.get("pin", ""), "status": "assigned",
                "people": case.get("people", 0), "text": case.get("text", ""), "created": t,
                "history": [{"status": "assigned", "at": t}]}
    # what the volunteer needs to find the place and call ahead (only they and coordinators see it)
    for k in ("contact", "lat", "lng"):
        if case.get(k):
            delivery[k] = case[k]
    try:
        table("cases").meta.client.transact_write_items(TransactItems=[
            {"Update": {"TableName": table("cases").name, "Key": {"case_id": case["case_id"]},
                        "UpdateExpression": "SET #s = :ok, volunteer_name = :vn, history = list_append(history, :h)",
                        "ConditionExpression": "#s = :matched AND proof_status = :verified",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":ok": "approved", ":matched": "matched",
                                                      ":verified": "verified", ":vn": vname,
                                                      ":h": [{"status": "approved", "at": t}]}}},
            {"Update": {"TableName": table("resources").name, "Key": {"resource_id": case["resource_id"]},
                        "UpdateExpression": "SET quantity = quantity - :n, updated = :t",
                        "ConditionExpression": "attribute_exists(resource_id) AND quantity >= :n",
                        "ExpressionAttributeValues": {":n": n, ":t": t}}},
            {"Put": {"TableName": table("deliveries").name, "Item": delivery,
                     "ConditionExpression": "attribute_not_exists(delivery_id)"}},
        ])
    except ClientError as e:
        if e.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        codes = cancellation_codes(e)
        print("approve refused", case["case_id"], codes)
        if len(codes) > 1 and codes[0] in ("None", None) and codes[1] == "ConditionalCheckFailed":
            raise ApiError(409, "Not enough %s left at %s any more. Try Re-match."
                           % (unit(case["need"]), case.get("resource_name", "this stock point")))
        raise ApiError(409, "This case was already approved by someone else")
    what = amount(n, case["need"])
    notify(case.get("reporter_id"), "Approved: %s will bring %s" % (vname, what),
           "From %s. You'll see it here when they pick it up." % case.get("resource_name", "a shelter nearby"),
           case["case_id"])
    notify(case["volunteer_id"], "New delivery: %s" % what,
           "To %s %s. Take it from %s." % (case.get("area") or "the area", case.get("pin", ""),
                                            case.get("resource_name", "your shelf")), case["case_id"])
    return 200, {"status": "approved", "delivery_id": delivery["delivery_id"], "quantity_used": n}


def get_proof(event, body, params):
    """Short-lived (10 min) links so a coordinator can look at the photos / videos."""
    admin = require_role(event, "admin")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case:
        raise ApiError(404, "No such case")
    print("proof viewed", case["case_id"], "by", admin["user_id"])  # audit trail in CloudWatch
    return 200, {"proof_status": case.get("proof_status", "pending"), "files": view_links(case.get("proof"))}


def verify_proof(event, body, params):
    """Genuine: the case may now be approved. Not genuine: the case is closed as rejected."""
    admin = require_role(event, "admin")
    genuine = body.get("genuine")
    if not isinstance(genuine, bool):
        raise ApiError(400, "Say whether the proof looks genuine")
    note = str(body.get("note") or "").strip()[:200]
    t = now()
    if genuine:
        expr = "SET proof_status = :p, proof_checked_by = :a, proof_checked_at = :t"
        values = {":p": "verified", ":a": admin["user_id"], ":t": t}
    else:
        expr = ("SET proof_status = :p, #s = :r, proof_checked_by = :a, proof_checked_at = :t, "
                "proof_note = :n, history = list_append(history, :h) REMOVE resource_id, resource_name, volunteer_id")
        values = {":p": "rejected", ":r": "rejected", ":a": admin["user_id"], ":t": t, ":n": note,
                  ":h": [{"status": "rejected", "at": t}]}
    values.update({":u": "unmatched", ":m": "matched", ":pending": "pending"})
    case_id = params.get("id", "")
    case = table("cases").get_item(Key={"case_id": case_id}).get("Item")
    if not case:
        raise ApiError(404, "No such case")

    def mark(cid):
        table("cases").update_item(
            Key={"case_id": cid}, UpdateExpression=expr,
            ConditionExpression="#s IN (:u, :m) AND proof_status = :pending",
            ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues=values)
    try:
        mark(case_id)
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(409, "This proof was already checked, or the case is closed")
        raise
    # the other things asked for in the same report share this proof: same decision for them
    for sibling in case.get("group_cases") or []:
        if sibling != case_id:
            try:
                mark(sibling)
            except ClientError as e:
                if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
    if genuine:
        notify(case.get("reporter_id"), "Your proof was checked ✓",
               "A coordinator will now send what is available.", case_id)
    else:
        notify(case.get("reporter_id"), "We could not confirm your report",
               note or "The photo or video did not show the need clearly. You can report again with a clearer one.",
               case_id)
    return 200, {"proof_status": "verified" if genuine else "rejected"}


def rematch(event, body, params):
    require_role(event, "admin")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case:
        raise ApiError(404, "No such case")
    if case["status"] not in ("unmatched", "matched"):
        raise ApiError(409, "Only open cases can be re-matched")
    best = find_stock(case)
    if not best:
        table("cases").update_item(Key={"case_id": case["case_id"]}, UpdateExpression="SET #s = :u REMOVE resource_id, resource_name, volunteer_id",
                                   ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":u": "unmatched"})
        raise ApiError(409, "Still no %s stock in PIN %s that covers %s %s"
                       % (label(case["need"]).lower(), case.get("pin") or "?", case.get("quantity"), unit(case["need"])))
    t = now()
    table("cases").update_item(
        Key={"case_id": case["case_id"]},
        UpdateExpression="SET #s = :m, resource_id = :r, resource_name = :rn, volunteer_id = :v, "
                         "history = list_append(history, :h)",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":m": "matched", ":r": best["resource_id"], ":rn": best["name"],
                                   ":v": best["owner_id"], ":h": [{"status": "matched", "at": t}]})
    return 200, {"status": "matched", "resource_name": best["name"]}


def set_category(event, body, params):
    """Coordinator corrects the category or head count of an open case, then it is re-matched."""
    require_role(event, "admin")
    need = body.get("category")
    if need not in CATEGORIES:
        raise ApiError(400, "Unknown category")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case or case["status"] not in ("unmatched", "matched"):
        raise ApiError(409, "Only open cases can be changed")
    qty = case.get("quantity") or 1
    if body.get("quantity") not in (None, ""):
        qty = integer(body["quantity"], 1, 500, "Quantity")
    table("cases").update_item(
        Key={"case_id": case["case_id"]},
        UpdateExpression="SET need = :n, quantity = :q, #s = :u REMOVE resource_id, resource_name, volunteer_id",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":n": need, ":q": qty, ":u": "unmatched"})
    try:
        return rematch(event, body, params)
    except ApiError as e:
        if e.status == 409:
            return 200, {"status": "unmatched", "message": e.message}
        raise


def decide_volunteer(approve):
    """Approve: the account becomes an active volunteer. Reject: it goes back to a normal citizen."""
    def fn(event, body, params):
        require_role(event, "admin")
        role, status, note = ("volunteer", "active", "approved") if approve else ("citizen", "active", "rejected")
        try:
            out = table("users").update_item(
                Key={"user_id": params.get("id", "")},
                UpdateExpression="SET #r = :role, #s = :status, volunteer_request = :note, reviewed_at = :t",
                ConditionExpression="#r = :vol AND #s = :pending",
                ExpressionAttributeNames={"#s": "status", "#r": "role"},
                ExpressionAttributeValues={":role": role, ":status": status, ":note": note, ":t": now(),
                                           ":vol": "volunteer", ":pending": "pending"},
                ReturnValues="ALL_NEW")
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ApiError(409, "This volunteer is not waiting for a decision")
            raise
        notify(out["Attributes"]["user_id"],
               "You're a verified volunteer now ✓" if approve else "Your volunteer application was not approved",
               "Add what you can give on your shelf." if approve else "You can update your details and apply again.")
        return 200, {"user_id": out["Attributes"]["user_id"], "volunteer_request": note}
    return fn


lambda_handler = router({
    "GET /admin/overview": overview,
    "GET /admin/cases": list_cases,
    "GET /admin/resources": list_resources,
    "GET /admin/deliveries": list_deliveries,
    "GET /admin/volunteers": list_volunteers,
    "POST /admin/cases/{id}/approve": approve_case,
    "POST /admin/cases/{id}/rematch": rematch,
    "POST /admin/cases/{id}/category": set_category,
    "GET /admin/cases/{id}/proof": get_proof,
    "POST /admin/cases/{id}/verify": verify_proof,
    "POST /admin/volunteers/{id}/approve": decide_volunteer(True),
    "POST /admin/volunteers/{id}/reject": decide_volunteer(False),
})
