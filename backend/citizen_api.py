"""CITIZEN portal Lambda (signed in): my profile, report a need, track my reports.

Also hosts /me, which every signed-in user calls first to learn their role, and /me/notifications.
"""
import time

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from sardi.cases import new_cases, public_view
from sardi.proof import avatar_link, check_avatar, upload_ticket
from sardi.core import (ApiError, current_user, newest_first, now, phone, pin, query_all, require_role,
                        router, table, text)

PROFILE_FIELDS = ("user_id", "username", "email", "role", "status", "display_name", "area", "pin", "org",
                  "phone", "volunteer_request", "created", "show_face", "show_org")


def profile(user):
    out = {k: user[k] for k in PROFILE_FIELDS if k in user}
    if user.get("avatar_key"):
        out["avatar_url"] = avatar_link(user["avatar_key"])
    return out


def get_me(event, body, params):
    return 200, profile(current_user(event))


def update_me(event, body, params):
    """Edit your profile. Asking to become a volunteer puts the account in 'pending' for an admin."""
    user = current_user(event)
    names, values, sets = {}, {}, []

    def put(field, value):
        names["#" + field] = field
        values[":" + field] = value
        sets.append("#%s = :%s" % (field, field))

    put("display_name", text(body, "display_name", 40, required=True, label="Name"))
    put("area", text(body, "area", 80))
    put("pin", pin(body.get("pin")))
    wants = body.get("role")
    if wants == "volunteer" and user["role"] == "citizen":
        put("org", text(body, "org", 80, required=True, label="Shelter or group name"))
        put("phone", phone(body.get("phone"), required=True))  # volunteers only, exactly 10 digits
        put("role", "volunteer")
        put("status", "pending")
    elif wants not in (None, "", user["role"]):
        raise ApiError(400, "You can only ask to become a volunteer")
    elif user["role"] == "volunteer":
        put("org", text(body, "org", 80) or user.get("org", ""))
        put("phone", phone(body.get("phone")) or user.get("phone", ""))
    if user["role"] == "volunteer" or wants == "volunteer":
        # the Santa banner: a volunteer may show their own face, only if they say so
        if "avatar_key" in body:
            put("avatar_key", check_avatar(user["user_id"], body["avatar_key"]) if body["avatar_key"] else "")
        if "show_face" in body:
            put("show_face", bool(body["show_face"]))
        if "show_org" in body:  # list my shelter / NGO / kitchen on the home page "Who's helping" board
            put("show_org", bool(body["show_org"]))
    updated = table("users").update_item(
        Key={"user_id": user["user_id"]}, UpdateExpression="SET " + ", ".join(sets),
        ExpressionAttributeNames=names, ExpressionAttributeValues=values, ReturnValues="ALL_NEW")
    return 200, profile(updated["Attributes"])


def report(event, body, params):
    user = require_role(event, "citizen", "volunteer", "admin")
    cases = [public_view(c) for c in new_cases(body, reporter_id=user["user_id"])]
    # the first item's fields at top level (older clients), every item under "items"
    return 201, dict(cases[0], items=cases)


def proof_upload(event, body, params):
    """Step 1 of proof: a 5-minute ticket to upload one photo or video straight to S3.
    kind=avatar: a volunteer's own photo for the Santa banner on the home page."""
    user = require_role(event, "citizen", "volunteer", "admin")
    kind = "avatar" if body.get("kind") == "avatar" else "proof"
    if kind == "avatar" and user["role"] != "volunteer":
        raise ApiError(403, "Only volunteers can add a photo")
    return 200, upload_ticket(user["user_id"], body.get("content_type"), body.get("size"), kind)


def notifications(event, body, params):
    """The bell in the top bar: newest 30 messages and how many are new since the last look."""
    user = current_user(event)
    page = table("notifications").query(KeyConditionExpression=Key("user_id").eq(user["user_id"]),
                                        ScanIndexForward=False, Limit=30)
    items = page.get("Items", [])
    seen = str(user.get("seen_nid") or "")  # message ids sort by time, to the nanosecond
    return 200, {"items": [dict(i, new=i["nid"] > seen) for i in items],
                 "unread": sum(1 for i in items if i["nid"] > seen)}


def notifications_read(event, body, params):
    user = current_user(event)
    table("users").update_item(Key={"user_id": user["user_id"]}, UpdateExpression="SET seen_nid = :t",
                               ExpressionAttributeValues={":t": "%019d" % time.time_ns()})
    return 200, {"unread": 0}


def my_reports(event, body, params):
    user = current_user(event)
    items = query_all(table("cases"), "by_reporter", "reporter_id", user["user_id"])
    return 200, [public_view(c) for c in newest_first(items)]


def cancel(event, body, params):
    user = current_user(event)
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case or case.get("reporter_id") != user["user_id"]:
        raise ApiError(404, "No such report")
    try:
        table("cases").update_item(
            Key={"case_id": case["case_id"]},
            UpdateExpression="SET #s = :c, history = list_append(history, :h)",
            ConditionExpression="#s IN (:u, :m)",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":c": "cancelled", ":u": "unmatched", ":m": "matched",
                                       ":h": [{"status": "cancelled", "at": now()}]})
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            raise ApiError(409, "Help is already on the way, this report can no longer be cancelled")
        raise
    return 200, {"status": "cancelled"}


lambda_handler = router({
    "GET /me": get_me,
    "PUT /me": update_me,
    "POST /citizen/reports": report,
    "GET /citizen/reports": my_reports,
    "POST /citizen/reports/{id}/cancel": cancel,
    "POST /citizen/proof-upload": proof_upload,
    "GET /me/notifications": notifications,
    "POST /me/notifications/read": notifications_read,
})
