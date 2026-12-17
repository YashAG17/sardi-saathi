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


def new_case(body, reporter_id):
    """Only signed-in users report, and every report carries at least one photo or video."""
    description = str(body.get("text") or "").strip()
    if not description:
        raise ApiError(400, "Please describe what is needed")
    if len(description) > MAX_TEXT:
        raise ApiError(400, "Please keep the description under %d characters" % MAX_TEXT)
    form_pin = pin(body.get("pin"))
    chosen = body.get("category")
    if chosen not in (None, "", *NEEDS):
        raise ApiError(400, "Unknown category")
    proofs = attach(reporter_id, body.get("proof"))
    p, parsed_by = parse_report(description)
    people = p["people"]
    if body.get("people") not in (None, ""):
        people = integer(body["people"], 1, 500, "Number of people")
    need = chosen or p["need"]
    t = now()
    case = {"case_id": str(uuid.uuid4()), "reporter_id": reporter_id, "text": description,
            "people": people, "need": need,
            # one unit per person; if nobody said how many, plan for one
            "quantity": max(people, 1) if need in CATEGORIES else 0,
            "area": str(body.get("area") or "").strip()[:80] or p["area"],
            "pin": form_pin or p["pin"], "status": "unmatched", "parsed_by": parsed_by,
            "ai_need": p["need"], "created": t,
            "proof": proofs, "proof_status": "pending", "history": [{"status": "reported", "at": t}]}
    best = find_stock(case)
    if best:
        case.update(resource_id=best["resource_id"], resource_name=best["name"],
                    volunteer_id=best["owner_id"], status="matched")
        case["history"].append({"status": "matched", "at": t})
    table("cases").put_item(Item=case)
    return case


def public_view(case):
    """What a citizen may see about a case: no internal ids of volunteers."""
    keep = ("case_id", "people", "need", "quantity", "area", "pin", "status", "resource_name",
            "parsed_by", "ai_need", "created", "history", "text", "proof_status")
    out = {k: case[k] for k in keep if k in case}
    out["proof_count"] = len(case.get("proof") or [])
    return out
