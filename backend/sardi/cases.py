"""Creating a case and finding stock for it. Used by the citizen portal and by admin re-match."""
import uuid

from boto3.dynamodb.conditions import Attr

from .categories import CATEGORIES, NEEDS
from .core import ApiError, integer, now, pin, scan_all, table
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
    picked = chosen_categories(body)
    proofs = attach(reporter_id, body.get("proof"))
    p, parsed_by = parse_report(description)
    people = p["people"]
    if body.get("people") not in (None, ""):
        people = integer(body["people"], 1, 500, "Number of people")
    needs = picked or [p["need"]]
    t = now()
    group_id = str(uuid.uuid4())
    ids = [str(uuid.uuid4()) for _ in needs]
    cases = []
    for case_id, need in zip(ids, needs):
        case = {"case_id": case_id, "reporter_id": reporter_id, "text": description,
                "people": people, "need": need,
                # one unit per person; if nobody said how many, plan for one
                "quantity": max(people, 1) if need in CATEGORIES else 0,
                "area": str(body.get("area") or "").strip()[:80] or p["area"],
                "pin": form_pin or p["pin"], "status": "unmatched", "parsed_by": parsed_by,
                "ai_need": p["need"], "created": t, "group_id": group_id, "group_cases": ids,
                "proof": proofs, "proof_status": "pending", "history": [{"status": "reported", "at": t}]}
        best = find_stock(case)
        if best:
            case.update(resource_id=best["resource_id"], resource_name=best["name"],
                        volunteer_id=best["owner_id"], status="matched")
            case["history"].append({"status": "matched", "at": t})
        cases.append(case)
    with table("cases").batch_writer() as batch:
        for case in cases:
            batch.put_item(Item=case)
    return cases


def new_case(body, reporter_id):
    """Single-thing helper (first case of the report)."""
    return new_cases(body, reporter_id)[0]


def public_view(case):
    """What a citizen may see about a case: no internal ids of volunteers."""
    keep = ("case_id", "people", "need", "quantity", "area", "pin", "status", "resource_name",
            "parsed_by", "ai_need", "created", "history", "text", "proof_status", "group_id")
    out = {k: case[k] for k in keep if k in case}
    out["proof_count"] = len(case.get("proof") or [])
    out["group_size"] = len(case.get("group_cases") or [1])
    return out
