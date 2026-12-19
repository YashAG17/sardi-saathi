"""Creating a case and finding stock for it. Used by the citizen portal and by admin re-match."""
import uuid

from boto3.dynamodb.conditions import Attr

from .categories import CATEGORIES, NEEDS, amount, label, unit
from .core import ApiError, integer, location, notify, notify_admins, now, phone, pin, scan_all, table
from .parser import parse_report
from .proof import attach

MAX_TEXT = 500


def stock_lines(pin_code, need):
    """Every live stock line for this kind of help in this PIN, biggest first.

    One area can have many NGOs / volunteers holding the same thing; a request that is bigger than
    any one of them is split across several (see plan)."""
    if need not in CATEGORIES or not pin_code:
        return []
    found = scan_all(table("resources"), FilterExpression=Attr("pin").eq(pin_code) & Attr("category").eq(need)
                     & Attr("quantity").gt(0) & Attr("active").eq(True))
    return sorted(found, key=lambda r: (-int(r["quantity"]), r.get("name", "")))


MAX_SPLIT = 5  # at most this many stock points for one item (keeps the transaction small)


def plan(case, lines, used=None):
    """Greedy split of one item over the stock lines: biggest first, so a single line that covers
    everything is used alone. Returns ([(line, take)], how many are still missing).
    `used` remembers what earlier items in the same decision already took from a line."""
    used = {} if used is None else used
    left, out = int(case.get("quantity") or 0), []
    for r in lines:
        if left <= 0 or len(out) >= MAX_SPLIT:
            break
        have = int(r["quantity"]) - used.get(r["resource_id"], 0)
        if have <= 0:
            continue
        take = min(have, left)
        out.append((r, take))
        used[r["resource_id"]] = used.get(r["resource_id"], 0) + take
        left -= take
    return out, left


def find_stock(case):
    """Biggest live stock line for this case (any amount). None if there is nothing at all."""
    lines = stock_lines(case.get("pin"), case.get("need"))
    return lines[0] if lines else None


# items handed out one per person; the rest (medicine, kits) depend on who is sick etc.
PER_PERSON = ("blankets", "warm_clothes", "food", "shelter")


def check_report(parsed, people, items, form_people_given, ticked):
    """Compare the description with the numbers in the form. Returns short warnings for the
    coordinator (never blocks the report): wrong head count, amounts that differ, too few or too
    many things for the number of people, something written but not ticked."""
    notes = []
    said = int(parsed.get("people") or 0)
    if form_people_given and said and said != people:
        notes.append("Description says %d %s, form says %d." % (said, "person" if said == 1 else "people", people))
    amounts = parsed.get("amounts") or {}
    for need, qty in items:
        if need not in CATEGORIES:
            continue
        if need in amounts and amounts[need] != qty:
            notes.append("Description asks for %s, form says %s." % (amount(amounts[need], need), amount(qty, need)))
        if people and need in PER_PERSON and qty < (people + 1) // 2:
            notes.append("Only %s for %d people: maybe too few?" % (amount(qty, need), people))
        if people and qty > people * 2 + 2:
            notes.append("%s for %d %s: more than usually needed." % (amount(qty, need), people,
                                                                       "person" if people == 1 else "people"))
        if not people and qty > 10:
            notes.append("%s asked but the number of people is not given." % amount(qty, need))
    asked = {n for n, _ in items}
    if ticked:
        for need in parsed.get("needs") or []:
            if need in CATEGORIES and need not in asked:
                notes.append("Description also mentions %s, but it was not ticked." % label(need).lower())
    return notes[:6]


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
    contact = phone(body.get("contact"), label="Phone number for the volunteer")
    lat, lng = location(body)
    p, parsed_by = parse_report(description)
    people = p["people"]
    form_people = body.get("people") not in (None, "")
    if form_people:
        people = integer(body["people"], 1, 500, "Number of people")
    # nothing ticked: use every need the AI (or keyword reader) found in the words, with its number if given
    items = picked or [(n, (p.get("amounts") or {}).get(n)) for n in (p.get("needs") or [p["need"]])]
    # the reporter says how much; otherwise one unit per person (at least one)
    items = [(need, (qty or max(people, 1)) if need in CATEGORIES else 0) for need, qty in items]
    checks = check_report(p, people, items, form_people, bool(picked))
    t = now()
    group_id = str(uuid.uuid4())
    ids = [str(uuid.uuid4()) for _ in items]
    cases = []
    for case_id, (need, qty) in zip(ids, items):
        case = {"case_id": case_id, "reporter_id": reporter_id, "text": description,
                "people": people, "need": need, "quantity": qty, "quantity_asked": qty,
                "area": str(body.get("area") or "").strip()[:80] or p["area"],
                "pin": form_pin or p["pin"], "status": "unmatched", "parsed_by": parsed_by,
                "ai_need": p["need"], "created": t, "group_id": group_id, "group_cases": ids,
                "proof": proofs, "proof_status": "pending", "history": [{"status": "reported", "at": t}]}
        if checks:
            case["checks"] = checks  # what the description and the numbers disagree on, for the coordinator
        if contact:
            case["contact"] = contact  # only coordinators and the volunteer who delivers see it
        if lat:
            case.update(lat=lat, lng=lng)
        # "matched" = some stock of this kind exists in the PIN (maybe not all of it); the coordinator
        # sees the exact split when deciding, because stock can change until then
        best = find_stock(case)
        if best:
            case.update(resource_name=best["name"], status="matched")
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
            "contact", "lat", "lng", "volunteer_name", "eta_at", "tracker", "tracker_start", "proof_note",
            "quantity_asked", "waiting", "decline_note", "decline_reason", "declined_at", "split_from", "delivery_id")
    out = {k: case[k] for k in keep if k in case}
    out["proof_count"] = len(case.get("proof") or [])
    out["group_size"] = len(case.get("group_cases") or [1])
    return out
