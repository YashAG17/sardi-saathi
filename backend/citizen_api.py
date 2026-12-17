"""CITIZEN portal Lambda (signed in): my profile, report a need, track my reports.

Also hosts /me, which every signed-in user calls first to learn their role.
"""
from botocore.exceptions import ClientError

from sardi.cases import new_cases, public_view
from sardi.proof import upload_ticket
from sardi.core import (ApiError, current_user, newest_first, now, pin, query_all, require_role,
                        router, table, text)

PROFILE_FIELDS = ("user_id", "username", "email", "role", "status", "display_name", "area", "pin", "org",
                  "phone", "volunteer_request", "created")


def profile(user):
    return {k: user[k] for k in PROFILE_FIELDS if k in user}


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
        put("phone", text(body, "phone", 20, required=True, label="Phone"))  # volunteers only
        put("role", "volunteer")
        put("status", "pending")
    elif wants not in (None, "", user["role"]):
        raise ApiError(400, "You can only ask to become a volunteer")
    elif user["role"] == "volunteer":
        put("org", text(body, "org", 80) or user.get("org", ""))
        put("phone", text(body, "phone", 20) or user.get("phone", ""))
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
    """Step 1 of proof: a 5-minute ticket to upload one photo or video straight to S3."""
    user = require_role(event, "citizen", "volunteer", "admin")
    return 200, upload_ticket(user["user_id"], body.get("content_type"), body.get("size"))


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
})
