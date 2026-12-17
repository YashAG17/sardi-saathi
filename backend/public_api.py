"""PUBLIC portal Lambda (no login): quick anonymous report + live impact numbers for the home page.

A person who sees someone freezing at night should not have to create an account first.
"""
from sardi.cases import new_case, public_view
from sardi.categories import CATEGORIES
from sardi.core import router, scan_all, table


def report(event, body, params):
    return 201, public_view(new_case(body, reporter_id="anonymous"))


def stats(event, body, params):
    cases = scan_all(table("cases"), ProjectionExpression="#s, people, need",
                     ExpressionAttributeNames={"#s": "status"})
    resources = scan_all(table("resources"), ProjectionExpression="quantity, active, category, owner_id")
    live = [r for r in resources if r.get("active")]
    by_category = {k: 0 for k in CATEGORIES}
    for r in live:
        if r.get("category") in by_category:
            by_category[r["category"]] += int(r.get("quantity") or 0)
    return 200, {
        "items_available": sum(by_category.values()),
        "stock_by_category": by_category,
        "open_cases": sum(1 for c in cases if c.get("status") in ("unmatched", "matched")),
        "people_helped": sum(int(c.get("people") or 0) for c in cases
                             if c.get("status") in ("approved", "delivered")),
        "helpers": len({r.get("owner_id") for r in live}),
    }


lambda_handler = router({
    "POST /public/reports": report,
    "GET /public/stats": stats,
})
