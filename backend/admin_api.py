"""ADMIN portal Lambda: overview, check proof, approve matches (atomic), re-match, approve volunteers.

Admins are people in the Cognito group "admin" (added with scripts/make_admin.sh).
"""
import uuid

from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from sardi.cases import plan, stock_lines
from sardi.categories import CATEGORIES, amount, label, unit
from sardi.proof import view_links
from sardi.core import (ApiError, cancellation_codes, get_user, integer, newest_first, notify, now,
                        require_role, router, scan_all, table)

ON_THE_WAY = ("approved", "picked_up", "on_the_way")
OPEN = ("unmatched", "matched")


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
        "waiting_for_stock": sum(1 for c in cases if c.get("waiting") and c["status"] in OPEN),
        "proof_to_check": sum(1 for c in cases if c.get("proof_status") == "pending"
                              and c["status"] in ("unmatched", "matched")),
    }


def list_cases(event, body, params):
    """Every case, newest first. Open ones carry a live "plan": which stock points (and whose) would
    cover it right now, and how many would still be missing. Nothing is reserved until Send."""
    require_role(event, "admin")
    cases = newest_first(scan_all(table("cases")))
    lines = {}
    for r in scan_all(table("resources")):
        if r.get("active") and int(r.get("quantity") or 0) > 0:
            lines.setdefault((r.get("pin"), r.get("category")), []).append(r)
    for group in lines.values():
        group.sort(key=lambda r: (-int(r["quantity"]), r.get("name", "")))
    names = volunteer_names({r["owner_id"] for group in lines.values() for r in group})
    for c in cases:
        if c.get("status") in OPEN and c.get("need") in CATEGORIES:
            allocs, short = plan(c, lines.get((c.get("pin"), c["need"]), []))
            c["plan"] = [{"resource_name": r.get("name", ""), "volunteer_name": names.get(r["owner_id"], "A volunteer"),
                          "take": take, "has": int(r["quantity"])} for r, take in allocs]
            c["short"] = short
    return 200, cases


def volunteer_names(ids):
    out = {}
    for uid in ids:
        if uid and uid not in out:
            out[uid] = ((get_user(uid) or {}).get("display_name") or "A volunteer")[:40]
    return out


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


def report_cases(report_id):
    """Every case of one report (they share group_id). Old single cases: the id is the case id."""
    found = scan_all(table("cases"), FilterExpression=Attr("group_id").eq(report_id)) if report_id else []
    if not found:
        c = table("cases").get_item(Key={"case_id": report_id}).get("Item") if report_id else None
        found = [c] if c else []
    return {c["case_id"]: c for c in found}


def id_list(value, what):
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ApiError(400, "%s must be a list of item ids" % what)
    return list(dict.fromkeys(value))


# why an item was not sent: (short label, what it means for the reporter, what they can do next).
# "No stock" is deliberately not here: an item without stock is ticked and waits instead.
DECLINE_REASONS = {
    "already_helped": ("already helped", "Someone has already given this to them.", "Nothing more is needed from you."),
    "duplicate": ("reported twice", "The same need is already on the board from another report.",
                  "You can follow it there; nothing is lost."),
    "not_found": ("place not found", "The volunteer could not find the place or reach anyone there.",
                  "Report again with a landmark, a map pin or your phone number."),
    "outside_area": ("outside Jaipur", "Sardi Saathi can only deliver inside Jaipur for now.",
                     "Please ask a local shelter or NGO."),
    "not_suitable": ("not the right help", "This is better handled by someone else (for example a hospital or the police).",
                     "If it is urgent, call 112."),
    "too_much": ("amount too large", "The amount asked does not match the number of people we could confirm.",
                 "Report again with the right count and we will send it."),
    "other": ("see note", "", "You can report again if it is still needed."),
}


class StockMoved(Exception):
    """Someone took stock between reading it and writing: plan again with fresh numbers."""


def decide_report(event, body, params):
    """THE key operation. The coordinator ticks what to send and crosses what to decline, for one
    whole report. For each ticked item the stock is split over every NGO / volunteer in the PIN that
    has some (biggest first). Whatever is missing stays open as "waiting for stock" (never silently
    declined). Everything is written in ONE DynamoDB transaction - all of it happens or none:
      - each item: open -> approved / waiting / declined  (only if still open: no double decision)
      - each stock line drops by what it gives            (only if enough remain: no overselling)
      - one delivery trip per volunteer, with all their items in it
    """
    admin = require_role(event, "admin")
    send, decline = id_list(body.get("send"), "send"), id_list(body.get("decline"), "decline")
    if not send and not decline:
        raise ApiError(400, "Tick what to send or cross what to decline")
    if set(send) & set(decline):
        raise ApiError(400, "An item cannot be both sent and declined")
    note = str(body.get("note") or "").strip()[:200]
    notes = body.get("notes") if isinstance(body.get("notes"), dict) else {}
    reasons = body.get("reasons") if isinstance(body.get("reasons"), dict) else {}
    for cid in decline:  # every "not sent" carries a reason the reporter can understand
        code = reasons.get(cid) or body.get("reason")
        if code not in DECLINE_REASONS:
            raise ApiError(400, "Pick a reason for each item you are not sending")
        if code == "other" and not str(notes.get(cid) or note).strip():
            raise ApiError(400, "Write a short reason when you pick Other")
        reasons[cid] = code
    for attempt in range(3):
        cases = report_cases(params.get("id", ""))
        for cid in send + decline:
            if cid not in cases:
                raise ApiError(404, "That item is not part of this report")
            if cases[cid]["status"] not in OPEN:
                raise ApiError(409, "%s was already decided by someone else. Refresh."
                               % label(cases[cid].get("need")))
        if any(cases[cid].get("proof_status") != "verified" for cid in send):
            raise ApiError(409, "Look at the proof and mark it genuine before sending anything")
        try:
            return 200, decide_once(cases, send, decline, note, notes, reasons, admin)
        except StockMoved:
            print("decide retry", params.get("id"), attempt)
    raise ApiError(409, "Stock changed while you were deciding. Refresh and try again.")


DROP_ON_COPY = ("resource_id", "resource_name", "volunteer_id", "volunteer_name", "waiting", "delivery_id",
                "checks", "plan", "short", "decline_note", "group_cases")


def decide_once(cases, send, decline, note, notes, reasons, admin):
    t, used, lines, outcome = now(), {}, {}, []
    for cid in send:
        c = cases[cid]
        key = (c.get("pin"), c.get("need"))
        if key not in lines:
            lines[key] = stock_lines(*key)
        allocs, short = plan(c, lines[key], used)
        outcome.append((c, allocs, short))
    names = volunteer_names({r["owner_id"] for _, allocs, _ in outcome for r, _ in allocs})
    trip_ids = {}
    for _, allocs, _ in outcome:
        for r, _ in allocs:
            trip_ids.setdefault(r["owner_id"], "d-" + uuid.uuid4().hex[:12])

    cases_tbl, res_tbl = table("cases").name, table("resources").name
    ops, kinds, trips = [], [], {}
    open_cond = "#s IN (:u, :m)"
    open_vals = {":u": "unmatched", ":m": "matched"}

    def add(op, kind):
        ops.append(op)
        kinds.append(kind)

    def copy_of(c, **fields):
        item = {k: v for k, v in c.items() if k not in DROP_ON_COPY}
        item.update(case_id=str(uuid.uuid4()), split_from=c["case_id"], **fields)
        return item

    report = []
    for c, allocs, short in outcome:
        parts = []
        for i, (r, take) in enumerate(allocs):
            vid = r["owner_id"]
            who = {"volunteer_id": vid, "volunteer_name": names[vid], "resource_id": r["resource_id"],
                   "resource_name": r.get("name", ""), "delivery_id": trip_ids[vid]}
            if i == 0:  # the original item becomes the first part
                case_id = c["case_id"]
                values = {":ap": "approved", ":q": take, ":asked": int(c.get("quantity") or 0), ":v": "verified",
                          ":h": [{"status": "approved", "at": t}], ":by": admin["user_id"], **open_vals}
                sets = ["#s = :ap", "quantity = :q", "quantity_asked = if_not_exists(quantity_asked, :asked)",
                        "history = list_append(history, :h)", "decided_by = :by"]
                for k, v in who.items():
                    sets.append("%s = :%s" % (k, k))
                    values[":" + k] = v
                add({"Update": {"TableName": cases_tbl, "Key": {"case_id": case_id},
                                "UpdateExpression": "SET " + ", ".join(sets) + " REMOVE waiting",
                                "ConditionExpression": open_cond + " AND proof_status = :v",
                                "ExpressionAttributeNames": {"#s": "status"},
                                "ExpressionAttributeValues": values}}, "case")
            else:  # every other NGO / volunteer gets its own piece of the same item
                piece = copy_of(c, status="approved", quantity=take, quantity_asked=take, decided_by=admin["user_id"],
                                history=list(c.get("history") or []) + [{"status": "approved", "at": t}], **who)
                case_id = piece["case_id"]
                add({"Put": {"TableName": cases_tbl, "Item": piece,
                             "ConditionExpression": "attribute_not_exists(case_id)"}}, "new")
            add({"Update": {"TableName": res_tbl, "Key": {"resource_id": r["resource_id"]},
                            "UpdateExpression": "SET quantity = quantity - :n, updated = :t",
                            "ConditionExpression": "attribute_exists(resource_id) AND quantity >= :n",
                            "ExpressionAttributeValues": {":n": take, ":t": t}}}, "stock")
            trips.setdefault(vid, []).append({"case_id": case_id, "need": c["need"], "quantity": take,
                                              "resource_id": r["resource_id"], "resource_name": r.get("name", "")})
            parts.append({"resource_name": r.get("name", ""), "volunteer_name": names[vid], "take": take})
        if allocs and short:  # the rest stays open, clearly marked, and is sent when stock arrives
            rest = copy_of(c, status="unmatched", waiting=True, quantity=short, quantity_asked=short,
                           history=list(c.get("history") or []) + [{"status": "waiting", "at": t}])
            add({"Put": {"TableName": cases_tbl, "Item": rest,
                         "ConditionExpression": "attribute_not_exists(case_id)"}}, "new")
        if not allocs:  # nothing in this PIN right now: keep it open as waiting
            add({"Update": {"TableName": cases_tbl, "Key": {"case_id": c["case_id"]},
                            "UpdateExpression": "SET waiting = :w, #s = :u, history = list_append(history, :h)",
                            "ConditionExpression": open_cond + " AND proof_status = :v",
                            "ExpressionAttributeNames": {"#s": "status"},
                            "ExpressionAttributeValues": {":w": True, ":v": "verified",
                                                          ":h": [{"status": "waiting", "at": t}], **open_vals}}},
                "case")
        report.append({"case_id": c["case_id"], "need": c["need"], "asked": int(c.get("quantity") or 0),
                       "sent": sum(p["take"] for p in parts), "short": short, "parts": parts, "declined": False})

    for cid in decline:
        c = cases[cid]
        why = str(notes.get(cid) or note).strip()[:200]
        code = reasons[cid]
        add({"Update": {"TableName": cases_tbl, "Key": {"case_id": cid},
                        "UpdateExpression": "SET #s = :d, decline_note = :n, decline_reason = :r, declined_at = :t, "
                                            "decided_by = :by, history = list_append(history, :h) REMOVE waiting",
                        "ConditionExpression": open_cond, "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":d": "declined", ":n": why, ":r": code, ":t": t,
                                                      ":by": admin["user_id"],
                                                      ":h": [{"status": "declined", "at": t}], **open_vals}}},
            "case")
        report.append({"case_id": cid, "need": c.get("need"), "asked": int(c.get("quantity") or 0), "sent": 0,
                       "short": 0, "parts": [], "declined": True, "note": why, "reason": code})

    any_case = cases[(send + decline)[0]]
    deliveries = []
    for vid, items in trips.items():
        first = cases.get(items[0]["case_id"]) or any_case
        d = {"delivery_id": trip_ids[vid], "volunteer_id": vid, "volunteer_name": names[vid],
             "group_id": any_case.get("group_id") or any_case["case_id"], "reporter_id": any_case.get("reporter_id"),
             "items": items, "case_ids": [i["case_id"] for i in items],
             # first item at the top level too, for older screens
             "case_id": items[0]["case_id"], "need": items[0]["need"], "quantity": items[0]["quantity"],
             "resource_id": items[0]["resource_id"],
             "resource_name": " + ".join(dict.fromkeys(i["resource_name"] for i in items)),
             "area": first.get("area", ""), "pin": first.get("pin", ""), "status": "assigned",
             "people": first.get("people", 0), "text": first.get("text", ""), "created": t,
             "history": [{"status": "assigned", "at": t}]}
        for k in ("contact", "lat", "lng"):  # only this volunteer and coordinators see these
            if first.get(k):
                d[k] = first[k]
        add({"Put": {"TableName": table("deliveries").name, "Item": d,
                     "ConditionExpression": "attribute_not_exists(delivery_id)"}}, "trip")
        deliveries.append(d)
    if len(ops) > 100:
        raise ApiError(400, "Too many pieces in one decision. Send fewer items at once.")

    try:
        table("cases").meta.client.transact_write_items(TransactItems=ops)
    except ClientError as e:
        if e.response["Error"]["Code"] != "TransactionCanceledException":
            raise
        codes = cancellation_codes(e)
        print("decide refused", codes)
        failed = {kinds[i] for i, code in enumerate(codes) if code not in (None, "None") and i < len(kinds)}
        if "case" in failed:
            raise ApiError(409, "Someone else already decided one of these items. Refresh.")
        if "stock" in failed:
            raise StockMoved()
        raise ApiError(409, "Could not save the decision. Refresh and try again.")

    tell_reporter(any_case, report)
    for d in deliveries:
        what = " + ".join(amount(i["quantity"], i["need"]) for i in d["items"])
        notify(d["volunteer_id"], "New trip: %s" % what,
               "To %s %s, all in one trip. Take it from %s." % (d["area"] or "the area", d["pin"], d["resource_name"]),
               d["case_id"])
    return {"items": report, "deliveries": [d["delivery_id"] for d in deliveries]}


def parts_text(parts):
    return ", ".join("%d from %s (%s)" % (p["take"], p["resource_name"], p["volunteer_name"]) for p in parts)


def tell_reporter(case, report):
    """One clear message per item: what is coming, from whom, what is still missing, what was not sent."""
    who, cid = case.get("reporter_id"), case["case_id"]
    for r in report:
        name, asked = label(r["need"]), amount(r["asked"], r["need"])
        if r["declined"]:
            why = DECLINE_REASONS[r["reason"]]
            notify(who, "%s: not sent (%s)" % (name, why[0]),
                   "%s%s %s" % (why[1], (" Coordinator's note: " + r["note"] + ".") if r.get("note") else "", why[2]),
                   r["case_id"])
        elif r["sent"] and not r["short"] and len(r["parts"]) == 1:
            p = r["parts"][0]
            notify(who, "Approved: %s will bring %s" % (p["volunteer_name"], asked),
                   "From %s. You'll see it here when they pick it up." % p["resource_name"], r["case_id"])
        elif r["sent"] and not r["short"]:
            notify(who, "%s: all %s approved" % (name, asked), "Coming: %s." % parts_text(r["parts"]), r["case_id"])
        elif r["sent"]:
            notify(who, "%s: %s of %s on the way" % (name, r["sent"], asked),
                   "Coming: %s. %s are not available nearby yet; they stay on the board and are sent as soon as "
                   "someone adds stock." % (parts_text(r["parts"]), amount(r["short"], r["need"])), r["case_id"])
        else:
            notify(who, "%s: no stock nearby yet" % name,
                   "Nobody in PIN %s has %s right now. Your request for %s stays open and is sent when stock arrives."
                   % (case.get("pin") or "?", unit(r["need"]), asked), r["case_id"] or cid)


def approve_case(event, body, params):
    """Older single-item button: same as ticking just this one item in decide_report."""
    require_role(event, "admin")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case:
        raise ApiError(404, "No such case")
    if case["status"] in ON_THE_WAY + ("delivered",):
        raise ApiError(409, "This case was already approved by someone else")
    if case["status"] not in OPEN:
        raise ApiError(409, "This case is closed")
    if case.get("proof_status") != "verified":
        raise ApiError(409, "Look at the proof and mark it genuine before sending anything")
    if not stock_lines(case.get("pin"), case.get("need")):
        raise ApiError(409, "No %s stock in PIN %s yet. Try Re-match later." % (unit(case["need"]), case.get("pin") or "?"))
    _, out = decide_report(event, {"send": [case["case_id"]]}, {"id": case.get("group_id") or case["case_id"]})
    item = out["items"][0]
    return 200, {"status": "approved" if item["sent"] else "waiting",
                 "delivery_id": out["deliveries"][0] if out["deliveries"] else None,
                 "quantity_used": item["sent"], "short": item["short"]}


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
    """Look again: is there any stock of this kind in the PIN now? (The split is worked out on Send.)"""
    require_role(event, "admin")
    case = table("cases").get_item(Key={"case_id": params.get("id", "")}).get("Item")
    if not case:
        raise ApiError(404, "No such case")
    if case["status"] not in OPEN:
        raise ApiError(409, "Only open cases can be re-matched")
    lines = stock_lines(case.get("pin"), case.get("need"))
    if not lines:
        table("cases").update_item(Key={"case_id": case["case_id"]}, UpdateExpression="SET #s = :u REMOVE resource_id, resource_name, volunteer_id",
                                   ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":u": "unmatched"})
        raise ApiError(409, "Still no %s stock in PIN %s" % (label(case["need"]).lower(), case.get("pin") or "?"))
    t = now()
    total = sum(int(r["quantity"]) for r in lines)
    table("cases").update_item(
        Key={"case_id": case["case_id"]},
        UpdateExpression="SET #s = :m, resource_name = :rn, history = list_append(history, :h)",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":m": "matched", ":rn": lines[0].get("name", ""),
                                   ":h": [{"status": "matched", "at": t}]})
    return 200, {"status": "matched", "resource_name": lines[0].get("name", ""), "available": total,
                 "short": max(0, int(case.get("quantity") or 0) - total)}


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
        UpdateExpression="SET need = :n, quantity = :q, quantity_asked = :q, #s = :u "
                         "REMOVE resource_id, resource_name, volunteer_id",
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
    "POST /admin/reports/{id}/decide": decide_report,
    "POST /admin/cases/{id}/rematch": rematch,
    "POST /admin/cases/{id}/category": set_category,
    "GET /admin/cases/{id}/proof": get_proof,
    "POST /admin/cases/{id}/verify": verify_proof,
    "POST /admin/volunteers/{id}/approve": decide_volunteer(True),
    "POST /admin/volunteers/{id}/reject": decide_volunteer(False),
})
