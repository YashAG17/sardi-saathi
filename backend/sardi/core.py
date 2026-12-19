"""Shared building blocks for all four portal Lambdas: tables, responses, routing, auth."""
import json
import os
import re
import time
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

_ddb = None


def ddb():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb


def table(kind):
    """kind is one of: users, cases, resources, deliveries, notifications."""
    defaults = {"users": "Users", "cases": "Cases", "resources": "Resources", "deliveries": "Deliveries",
                "notifications": "Notifications"}
    return ddb().Table(os.environ.get("TABLE_" + kind.upper(), defaults[kind]))


def now():
    return int(time.time())


# ------------------------------------------------------------------ errors and responses

class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _json_default(o):
    if isinstance(o, Decimal):
        return int(o) if o % 1 == 0 else float(o)
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(type(o))


def resp(code, body):
    return {"statusCode": code, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body, default=_json_default)}


# ------------------------------------------------------------------ input helpers

def text(body, key, max_len=80, required=False, label=None):
    value = str(body.get(key) or "").strip()[:max_len]
    if required and not value:
        raise ApiError(400, "%s is required" % (label or key.replace("_", " ").capitalize()))
    return value


def pin(value, required=False):
    p = re.sub(r"\D", "", str(value or ""))
    if p and len(p) != 6:
        raise ApiError(400, "PIN code must be 6 digits")
    if required and not p:
        raise ApiError(400, "PIN code is required")
    return p


def integer(value, low, high, label):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ApiError(400, "%s must be a number" % label)
    if not low <= n <= high:
        raise ApiError(400, "%s must be between %d and %d" % (label, low, high))
    return n


def phone(value, required=False, label="Phone number"):
    """Indian mobile number: exactly 10 digits starting with 6-9. Spaces, dashes and a +91 / 0 prefix
    are allowed while typing and removed here, so '+91 98290-00000' is stored as '9829000000'."""
    raw = re.sub(r"[\s-]", "", str(value or ""))
    if not raw:
        if required:
            raise ApiError(400, "%s is required" % label)
        return ""
    if raw.startswith("+91"):
        raw = raw[3:]
    elif len(raw) == 12 and raw.startswith("91"):
        raw = raw[2:]
    elif len(raw) == 11 and raw.startswith("0"):
        raw = raw[1:]
    if not re.fullmatch(r"[6-9]\d{9}", raw):
        raise ApiError(400, "%s must be exactly 10 digits (a mobile number starting with 6, 7, 8 or 9)" % label)
    return raw


# ------------------------------------------------------------------ data helpers

def scan_all(tbl, **kwargs):
    items, start = [], None
    while True:
        if start:
            kwargs["ExclusiveStartKey"] = start
        page = tbl.scan(**kwargs)
        items.extend(page.get("Items", []))
        start = page.get("LastEvaluatedKey")
        if not start:
            return items


def query_all(tbl, index, key, value):
    items, start = [], None
    while True:
        kwargs = {"IndexName": index, "KeyConditionExpression": Key(key).eq(value)}
        if start:
            kwargs["ExclusiveStartKey"] = start
        page = tbl.query(**kwargs)
        items.extend(page.get("Items", []))
        start = page.get("LastEvaluatedKey")
        if not start:
            return items


def newest_first(items, field="created"):
    return sorted(items, key=lambda x: -int(x.get(field) or 0))


def cancellation_codes(error):
    """For a failed DynamoDB transaction: which items failed their condition."""
    return [r.get("Code") for r in error.response.get("CancellationReasons", [])]


def coord(value, low, high):
    """Optional map coordinate from the browser ("Use my location"). Stored as text: DynamoDB has no floats."""
    if value in (None, ""):
        return ""
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, "Location must be a number")
    if not low <= f <= high:
        raise ApiError(400, "Location is out of range")
    return "%.5f" % f


def location(body):
    lat, lng = coord(body.get("lat"), -90, 90), coord(body.get("lng"), -180, 180)
    return (lat, lng) if lat and lng else ("", "")


# ------------------------------------------------------------------ notifications

def notify(user_id, title, body="", case_id=""):
    """Put a message in someone's inbox (the bell in the top bar). Never breaks the main action."""
    if not user_id:
        return
    t = now()
    try:
        table("notifications").put_item(Item={
            "user_id": user_id, "nid": "%019d#%s" % (time.time_ns(), uuid.uuid4().hex[:6]), "at": t,
            "title": str(title)[:120], "body": str(body)[:300], "case_id": case_id or ""})
    except Exception as e:  # notifications are a courtesy; the real state lives in the case
        print("notify failed", user_id, repr(e))


def notify_admins(title, body="", case_id=""):
    try:
        admins = scan_all(table("users"), ProjectionExpression="user_id, #r",
                          ExpressionAttributeNames={"#r": "role"})
    except Exception as e:
        print("notify_admins failed", repr(e))
        return
    for a in admins:
        if a.get("role") == "admin":
            notify(a["user_id"], title, body, case_id)


# ------------------------------------------------------------------ auth

def claims(event):
    """Claims of the signed-in user, already verified by the API Gateway JWT authorizer."""
    return (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}


def groups(c):
    g = c.get("cognito:groups") or []
    if isinstance(g, str):  # API Gateway passes arrays as "[admin volunteer]"
        g = g.strip("[]").replace(",", " ").split()
    return set(g)


def get_user(user_id):
    return table("users").get_item(Key={"user_id": user_id}).get("Item")


def current_user(event, create=True):
    """Return the caller's profile, creating a citizen profile on first sign-in."""
    c = claims(event)
    sub = c.get("sub")
    if not sub:
        raise ApiError(401, "Please sign in")
    user = get_user(sub)
    is_admin = "admin" in groups(c)
    if user is None and create:
        username = c.get("cognito:username") or c.get("preferred_username") or ""
        if username == sub or "@" in username:  # pools that log in by email have no real username
            username = ""
        user = {"user_id": sub, "email": c.get("email", ""), "username": username,
                "role": "admin" if is_admin else "citizen", "status": "active",
                "display_name": (username or c.get("email", "").split("@")[0] or "friend")[:40],
                "created": now()}
        table("users").put_item(Item=user)
    if user is not None and is_admin and user.get("role") != "admin":
        user["role"], user["status"] = "admin", "active"
        table("users").update_item(Key={"user_id": sub}, UpdateExpression="SET #r = :a, #s = :ok",
                                   ExpressionAttributeNames={"#r": "role", "#s": "status"},
                                   ExpressionAttributeValues={":a": "admin", ":ok": "active"})
    return user


def require_role(event, *roles):
    user = current_user(event)
    if user.get("role") not in roles:
        raise ApiError(403, "This page is only for %s accounts" % " / ".join(roles))
    if user.get("status") == "pending":
        raise ApiError(403, "Your %s account is waiting for admin approval" % user.get("role"))
    if user.get("status") != "active":
        raise ApiError(403, "This account is not active")
    return user


# ------------------------------------------------------------------ routing

def router(routes):
    """Build a Lambda handler from {"METHOD /path": function(event, body, params)}."""
    def handler(event, context):
        route = event.get("routeKey", "")
        fn = routes.get(route)
        if fn is None:
            return resp(404, {"error": "Not found"})
        try:
            raw = event.get("body") or "{}"
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ApiError(400, "Body must be a JSON object")
        except json.JSONDecodeError:
            return resp(400, {"error": "Body must be valid JSON"})
        except ApiError as e:
            return resp(e.status, {"error": e.message})
        try:
            code, out = fn(event, body, event.get("pathParameters") or {})
            return resp(code, out)
        except ApiError as e:
            return resp(e.status, {"error": e.message})
        except Exception as e:  # visible in CloudWatch Logs
            print("ERROR", route, repr(e))
            return resp(500, {"error": "Server error, check CloudWatch logs"})
    return handler
