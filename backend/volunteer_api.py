"""VOLUNTEER portal Lambda: manage my stock (any category) and my assigned deliveries.

Only approved volunteers get in (require_role checks status == active).
"""
import uuid

from botocore.exceptions import ClientError

from sardi.categories import CATEGORIES, amount
from sardi.core import (ApiError, cancellation_codes, integer, location, newest_first, notify, now, pin,
                        query_all, require_role, router, table, text)

# a delivery moves forward only: assigned -> picked_up -> on_the_way -> delivered
STEPS = ("assigned", "picked_up", "on_the_way", "delivered")
STEP_TEXT = {"picked_up": "%s picked up %s for you",
             "on_the_way": "%s is on the way with %s",
             "delivered": "%s delivered %s. Stay warm!"}


def category(value):
    if value not in CATEGORIES:
        raise ApiError(400, "Please choose what kind of help this stock is")
    return value


def my_resources(event, body, params):
    me = require_role(event, "volunteer")
    return 200, sorted(query_all(table("resources"), "by_owner", "owner_id", me["user_id"]),
                       key=lambda r: r.get("name", ""))


def add_resource(event, body, params):
    me = require_role(event, "volunteer")
    item = {"resource_id": str(uuid.uuid4()), "owner_id": me["user_id"],
            "type": body.get("type") if body.get("type") in ("shelter", "volunteer", "ngo") else "shelter",
            "category": category(body.get("category")),
            "name": text(body, "name", 80, required=True, label="Name"),
            "area": text(body, "area", 80), "pin": pin(body.get("pin"), required=True),
            "quantity": integer(body.get("quantity", 0), 0, 100000, "Quantity"),
            "active": True, "updated": now()}
    table("resources").put_item(Item=item)
    return 201, item


def update_resource(event, body, params):
    me = require_role(event, "volunteer")
    sets, values = ["updated = :t"], {":t": now(), ":me": me["user_id"]}
    if "quantity" in body:
        sets.append("quantity = :q")
        values[":q"] = integer(body["quantity"], 0, 100000, "Quantity")
    if "active" in body:
        sets.append("active = :a")
        values[":a"] = bool(body["active"])
    try:
        out = table("resources").update_item(
            Key={"resource_id": params.get("id", "")}, UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="owner_id = :me", ExpressionAttributeValues=values,
            ReturnValues="ALL_NEW")
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(404, "No such stock item in your account")
        raise
    return 200, out["Attributes"]


def my_deliveries(event, body, params):
    me = require_role(event, "volunteer")
    return 200, newest_first(query_all(table("deliveries"), "by_volunteer", "volunteer_id", me["user_id"]))


def my_delivery(me, delivery_id):
    d = table("deliveries").get_item(Key={"delivery_id": delivery_id}).get("Item")
    if not d or d.get("volunteer_id") != me["user_id"]:
        raise ApiError(404, "No such delivery for you")
    return d


def move(me, d, step, eta_minutes=None):
    """Delivery and case move to the next step together, and only for the assigned volunteer."""
    current = d.get("status")
    if STEPS.index(step) <= STEPS.index(current if current in STEPS else "delivered"):
        raise ApiError(409, "This delivery is already %s" % current.replace("_", " "))
    t = now()
    h = [{"status": step, "at": t}]
    d_sets = "SET #s = :next, history = list_append(if_not_exists(history, :empty), :h)"
    d_values = {":next": step, ":me": me["user_id"], ":now": current, ":h": h, ":empty": []}
    c_sets = "SET #s = :next, history = list_append(history, :h)"
    c_values = {":next": step, ":h": h}
    # the case may be at any earlier step (approved, picked_up...) but never closed or delivered
    earlier = ("approved",) + STEPS[1:STEPS.index(step)]
    c_values.update({":e%d" % i: st for i, st in enumerate(earlier)})
    c_cond = "#s IN (%s)" % ", ".join(":e%d" % i for i in range(len(earlier)))
    extra = {}
    if step == "delivered":
        extra = {"delivered_at": t}
    if eta_minutes is not None:
        extra["eta_at"] = t + eta_minutes * 60
    for k, v in extra.items():
        d_sets += ", %s = :%s" % (k, k)
        c_sets += ", %s = :%s" % (k, k)
        d_values[":" + k] = c_values[":" + k] = v
    if step == "delivered":
        # the trip is over: forget where the volunteer was
        d_sets += " REMOVE tracker"
        c_sets += " REMOVE tracker, tracker_start"
    try:
        table("deliveries").meta.client.transact_write_items(TransactItems=[
            {"Update": {"TableName": table("deliveries").name, "Key": {"delivery_id": d["delivery_id"]},
                        "UpdateExpression": d_sets,
                        "ConditionExpression": "#s = :now AND volunteer_id = :me",
                        "ExpressionAttributeNames": {"#s": "status"}, "ExpressionAttributeValues": d_values}},
            {"Update": {"TableName": table("cases").name, "Key": {"case_id": d["case_id"]},
                        "UpdateExpression": c_sets, "ConditionExpression": c_cond,
                        "ExpressionAttributeNames": {"#s": "status"}, "ExpressionAttributeValues": c_values}},
        ])
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            print("step refused", d["delivery_id"], step, cancellation_codes(e))
            raise ApiError(409, "Someone already changed this delivery. Refresh and try again.")
        raise
    case = table("cases").get_item(Key={"case_id": d["case_id"]}).get("Item") or {}
    what = amount(d.get("quantity"), d.get("need"))
    msg = STEP_TEXT[step] % (me.get("display_name") or "Your volunteer", what)
    soon = " Reaching in about %d min." % eta_minutes if eta_minutes else ""
    notify(case.get("reporter_id"), msg, (d.get("area") or "") + soon, d["case_id"])
    return {"status": step, "eta_at": extra.get("eta_at")}


def set_step(event, body, params):
    """Picked up / On the way (with an optional "reaching in N minutes")."""
    me = require_role(event, "volunteer")
    step = body.get("status")
    if step not in ("picked_up", "on_the_way"):
        raise ApiError(400, "Status must be picked_up or on_the_way")
    eta = None
    if body.get("eta_minutes") not in (None, ""):
        eta = integer(body["eta_minutes"], 1, 600, "Minutes")
    return 200, move(me, my_delivery(me, params.get("id", "")), step, eta)


def share_location(event, body, params):
    """The volunteer's phone sends where it is every ~20 s while on the way: the reporter sees it move."""
    me = require_role(event, "volunteer")
    d = my_delivery(me, params.get("id", ""))
    if d.get("status") not in ("picked_up", "on_the_way"):
        raise ApiError(409, "Share your location once you have picked the things up")
    lat, lng = location(body)
    if not lat:
        raise ApiError(400, "Location missing")
    t = now()
    tracker = {"lat": lat, "lng": lng, "at": t}
    table("deliveries").update_item(Key={"delivery_id": d["delivery_id"]}, UpdateExpression="SET tracker = :p",
                                    ExpressionAttributeValues={":p": tracker})
    try:  # first point is kept so the reporter's progress bar knows where the trip started
        table("cases").update_item(
            Key={"case_id": d["case_id"]},
            UpdateExpression="SET tracker = :p, tracker_start = if_not_exists(tracker_start, :p)",
            ConditionExpression="#s IN (:a, :b)", ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":p": tracker, ":a": "picked_up", ":b": "on_the_way"})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return 200, {"tracker": tracker}


def mark_delivered(event, body, params):
    """Delivery and case flip to 'delivered' together, and only for the assigned volunteer."""
    me = require_role(event, "volunteer")
    d = my_delivery(me, params.get("id", ""))
    if d.get("status") == "delivered":
        raise ApiError(409, "This delivery is already marked as delivered")
    return 200, move(me, d, "delivered")


lambda_handler = router({
    "GET /volunteer/resources": my_resources,
    "POST /volunteer/resources": add_resource,
    "PUT /volunteer/resources/{id}": update_resource,
    "GET /volunteer/deliveries": my_deliveries,
    "POST /volunteer/deliveries/{id}/delivered": mark_delivered,
    "POST /volunteer/deliveries/{id}/status": set_step,
    "POST /volunteer/deliveries/{id}/location": share_location,
})
