"""PUBLIC portal Lambda (no login): live impact numbers and "tonight's Santas" for the home page.

Reporting a need or offering stock needs an account (citizen / volunteer portals), so every
request can be traced to a verified email and checked against its photo or video proof.
Nothing here identifies the people who were helped: only volunteers' first names, what was
brought and the area. A volunteer's face shows only if they uploaded it and ticked "show my face".
"""
from boto3.dynamodb.conditions import Attr

from sardi.categories import CATEGORIES
from sardi.core import newest_first, now, router, scan_all, table
from sardi.proof import avatar_link

HELPED = ("approved", "picked_up", "on_the_way", "delivered")
SANTAS = 10


def stats(event, body, params):
    cases = scan_all(table("cases"), ProjectionExpression="case_id, #s, people, need, quantity, group_id",
                     ExpressionAttributeNames={"#s": "status"})
    resources = scan_all(table("resources"), ProjectionExpression="quantity, active, category, owner_id, #t, area",
                         ExpressionAttributeNames={"#t": "type"})
    live = [r for r in resources if r.get("active")]
    by_category = {k: 0 for k in CATEGORIES}
    for r in live:
        if r.get("category") in by_category:
            by_category[r["category"]] += int(r.get("quantity") or 0)
    groups = {}  # one report asking for food and blankets for 3 people is still 3 people
    for c in cases:
        if c.get("status") in HELPED:
            groups[c.get("group_id") or c["case_id"]] = int(c.get("people") or 0)
    return 200, {
        "items_available": sum(by_category.values()),
        "stock_by_category": by_category,
        "open_cases": sum(1 for c in cases if c.get("status") in ("unmatched", "matched")),
        "people_helped": sum(groups.values()),
        "items_delivered": sum(int(c.get("quantity") or 0) for c in cases if c.get("status") == "delivered"),
        "on_the_way": sum(1 for c in cases if c.get("status") in ("picked_up", "on_the_way")),
        "helpers": len({r.get("owner_id") for r in live}),
        "santas": santas(),
        "helping": helping(resources),
        "at": now(),
    }


def santas():
    """The newest finished deliveries, for the Santa banner: who brought what, where, when."""
    done = [d for d in scan_all(table("deliveries")) if d.get("status") == "delivered"]
    out, faces = [], {}
    for d in newest_first(done, "delivered_at")[:SANTAS]:
        vid = d.get("volunteer_id")
        if vid not in faces:
            u = table("users").get_item(Key={"user_id": vid}).get("Item") or {}
            shown = bool(u.get("show_face"))  # the volunteer chose to appear by name (and photo)
            faces[vid] = (shown, avatar_link(u.get("avatar_key"), 3600) if shown and u.get("avatar_key") else "")
        shown, face = faces[vid]
        name = (d.get("volunteer_name") or "").split(" ")[0] if shown else ""
        out.append({"name": name or "A Santa", "face": face,
                    "need": d.get("need"), "quantity": d.get("quantity"),
                    "items": [{"need": i.get("need"), "quantity": i.get("quantity")} for i in d.get("items") or []],
                    "area": d.get("area") or d.get("pin"),
                    "at": d.get("delivered_at")})
    return out


KINDS = {"ngo": "NGO", "shelter": "Shelter", "kitchen": "Home kitchen", "volunteer": "Volunteer"}
BOARD = 12


def helping(resources):
    """The "Who's helping" board: shelters, NGOs and home kitchens that chose to be listed
    (show_org), with what they have handed over and what is on their shelf now."""
    users = scan_all(table("users"), FilterExpression=Attr("show_org").eq(True) & Attr("role").eq("volunteer"))
    if not users:
        return []
    given = {}
    for d in scan_all(table("deliveries")):
        if d.get("status") != "delivered":
            continue
        mine = given.setdefault(d.get("volunteer_id"), {})
        for i in d.get("items") or [{"need": d.get("need"), "quantity": d.get("quantity")}]:
            if i.get("need") in CATEGORIES:
                mine[i["need"]] = mine.get(i["need"], 0) + int(i.get("quantity") or 0)
    out = []
    for u in users:
        lines = [r for r in resources if r.get("owner_id") == u["user_id"]]
        kinds = [r.get("type") for r in lines if r.get("type") in KINDS]
        kind = max(set(kinds), key=kinds.count) if kinds else "volunteer"
        out.append({"name": (u.get("org") or u.get("display_name") or "Helper")[:60], "kind": KINDS[kind],
                    "area": u.get("area") or next((r.get("area") for r in lines if r.get("area")), ""),
                    "given": given.get(u["user_id"], {}),
                    "on_shelf": sum(int(r.get("quantity") or 0) for r in lines if r.get("active"))})
    out.sort(key=lambda h: (-sum(h["given"].values()), -h["on_shelf"], h["name"]))
    return out[:BOARD]


lambda_handler = router({
    "GET /public/stats": stats,
})
