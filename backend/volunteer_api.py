"""VOLUNTEER portal Lambda: manage my stock (any category) and my assigned deliveries.

Only approved volunteers get in (require_role checks status == active).
"""
import uuid

from botocore.exceptions import ClientError

from sardi.categories import CATEGORIES
from sardi.core import (ApiError, cancellation_codes, integer, newest_first, now, pin, query_all,
                        require_role, router, table, text)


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


def mark_delivered(event, body, params):
    """Delivery and case flip to 'delivered' together, and only for the assigned volunteer."""
    me = require_role(event, "volunteer")
    d = table("deliveries").get_item(Key={"delivery_id": params.get("id", "")}).get("Item")
    if not d or d.get("volunteer_id") != me["user_id"]:
        raise ApiError(404, "No such delivery for you")
    t = now()
    client = table("deliveries").meta.client
    try:
        client.transact_write_items(TransactItems=[
            {"Update": {"TableName": table("deliveries").name, "Key": {"delivery_id": d["delivery_id"]},
                        "UpdateExpression": "SET #s = :done, delivered_at = :t",
                        "ConditionExpression": "#s = :assigned AND volunteer_id = :me",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":done": "delivered", ":assigned": "assigned",
                                                      ":me": me["user_id"], ":t": t}}},
            {"Update": {"TableName": table("cases").name, "Key": {"case_id": d["case_id"]},
                        "UpdateExpression": "SET #s = :done, history = list_append(history, :h)",
                        "ConditionExpression": "#s = :approved",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":done": "delivered", ":approved": "approved",
                                                      ":h": [{"status": "delivered", "at": t}]}}},
        ])
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            print("delivered refused", d["delivery_id"], cancellation_codes(e))
            raise ApiError(409, "This delivery is already marked as delivered")
        raise
    return 200, {"status": "delivered"}


lambda_handler = router({
    "GET /volunteer/resources": my_resources,
    "POST /volunteer/resources": add_resource,
    "PUT /volunteer/resources/{id}": update_resource,
    "GET /volunteer/deliveries": my_deliveries,
    "POST /volunteer/deliveries/{id}/delivered": mark_delivered,
})
