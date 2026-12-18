"""Creating a case and finding stock for it. Used by the citizen portal and by admin re-match."""
import re
import uuid

from boto3.dynamodb.conditions import Attr

from .categories import CATEGORIES, NEEDS, amount, unit
from .core import ApiError, integer, location, notify, notify_admins, now, pin, scan_all, table
from .parser import parse_report
from .proof import attach

MAX_TEXT = 500


def find_stock(case):
    """Best live stock line in the same PIN and category that covers the whole quantity."""
    qty = int(case.get("quantity") or 0)
    if case.get("need") not in CATEGORIES or qty <= 0 or not case.get("pin"):
        return None
    found = scan_all(table("resources"), FilterExpression=Attr("pin").eq(case["pin"])
                     & Attr("category").eq(case["need"]) & Attr("quantity").gte(qty)
                     & Attr("active").eq(True))
    return max(found, key=lambda r: r["quantity"]) if found else None


MAX_ITEMS = 4


def chosen_items(body):
    """What exactly is asked for: [(category, quantity or None)], up to 4 things.

    New clients send items=[{category, quantity}] (ticked tags with how much of each).
    Older clients send categories=[...] or a single category; then the quantity follows the head count.
    """
    raw = body.get("items")
    if raw not in (None, "", []):
        if not isinstance(raw, list):
            raise ApiError(400, "items must be a list")
        out, seen = [], set()
        for it in raw:
            if not isinstance(it, dict) or it.get("category") not in CATEGORIES:
                raise ApiError(400, "Unknown category")
            if it["category"] in seen:
                continue
            seen.add(it["category"])
            qty = None
            if it.get("quantity") not in (None, ""):
                qty = integer(it["quantity"], 1, 500, "How many " + unit(it["category"]))
            out.append((it["category"], qty))
        if len(out) > MAX_ITEMS:
            raise ApiError(400, "Pick up to %d things per report" % MAX_ITEMS)
        return out
    return [(c, None) for c in chosen_categories(body)]


def chosen_categories(body):
    """The reporter may tick several things at once (food + warm clothes...). Old clients send one."""
    raw = body.get("categories")
    if raw in (None, "", []):
        raw = [body["category"]] if body.get("category") not in (None, "") else []
    if not isinstance(raw, list):
        raise ApiError(400, "categories must be a list")
    picked = []
    for c in raw:
        if c not in NEEDS:
            raise ApiError(400, "Unknown category")
        if c not in picked:
            picked.append(c)
    if len(picked) > MAX_ITEMS:
        raise ApiError(400, "Pick up to %d things per report" % MAX_ITEMS)
    return picked


def new_cases(body, reporter_id):
    """One report -> one case per thing needed, sharing the same words, place and proof.

    Each thing gets its own case so it is matched, approved (with the no-oversell transaction) and
    delivered on its own; they are linked by group_id so the coordinator checks the proof once.
    Only signed-in users report, and every report carries at least one photo or video.
    """
    description = str(body.get("text") or "").strip()
    if not description:
        raise ApiError(400, "Please describe what is needed")
    if len(description) > MAX_TEXT:
        raise ApiError(400, "Please keep the description under %d characters" % MAX_TEXT)
    form_pin = pin(body.get("pin"))
    picked = chosen_items(body)
    proofs = attach(reporter_id, body.get("proof"))
    contact = re.sub(r"[^\d+ -]", "", str(body.get("contact") or ""))[:20].strip()
    lat, lng = location(body)
    p, parsed_by = parse_report(description)
    people = p["people"]
    if body.get("people") not in (None, ""):
        people = integer(body["people"], 1, 500, "Number of people")
    # nothing ticked: use every need the AI (or keyword reader) found in the words
    items = picked or [(n, None) for n in (p.get("needs") or [p["need"]])]
    t = now()
    group_id = str(uuid.uuid4())
    ids = [str(uuid.uuid4()) for _ in items]
    cases = []
    for case_id, (need, qty) in zip(ids, items):
        case = {"case_id": case_id, "reporter_id": reporter_id, "text": description,
                "people": people, "need": need,
                # the reporter says how much; otherwise one unit per person (at least one)
                "quantity": (qty or max(people, 1)) if need in CATEGORIES else 0,
                "area": str(body.get("area") or "").strip()[:80] or p["area"],
                "pin": form_pin or p["pin"], "status": "unmatched", "parsed_by": parsed_by,
                "ai_need": p["need"], "created": t, "group_id": group_id, "group_cases": ids,
                "proof": proofs, "proof_status": "pending", "history": [{"status": "reported", "at": t}]}
        if contact:
            case["contact"] = contact  # only coordinators and the volunteer who delivers see it
        if lat:
            case.update(lat=lat, lng=lng)
        best = find_stock(case)
        if best:
            case.update(resource_id=best["resource_id"], resource_name=best["name"],
                        volunteer_id=best["owner_id"], status="matched")
            case["history"].append({"status": "matched", "at": t})
        cases.append(case)
    with table("cases").batch_writer() as batch:
        for case in cases:
            batch.put_item(Item=case)
    what = ", ".join(amount(c["quantity"], c["need"]) for c in cases)
    notify(reporter_id, "Your report is on the board", "Asked for %s. A coordinator will check your proof next." % what,
           cases[0]["case_id"])
    notify_admins("New report to check", "%s in %s %s" % (what, cases[0]["area"] or "area not given",
                                                          cases[0]["pin"]), cases[0]["case_id"])
    return cases


def new_case(body, reporter_id):
    """Single-thing helper (first case of the report)."""
    return new_cases(body, reporter_id)[0]


def public_view(case):
    """What a citizen may see about a case: no internal ids of volunteers."""
    keep = ("case_id", "people", "need", "quantity", "area", "pin", "status", "resource_name",
            "parsed_by", "ai_need", "created", "history", "text", "proof_status", "group_id",
            "contact", "lat", "lng", "volunteer_name", "eta_at", "tracker", "tracker_start", "proof_note")
    out = {k: case[k] for k in keep if k in case}
    out["proof_count"] = len(case.get("proof") or [])
    out["group_size"] = len(case.get("group_cases") or [1])
    return out
