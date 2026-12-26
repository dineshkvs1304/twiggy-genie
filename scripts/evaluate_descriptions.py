"""Live description benchmark, kept separate from the supplied sample."""
import json
import statistics
import time
import os
import httpx

from evaluate_genie import DISHES, ORIGIN, ROOT, eligible, model_estimate, send

# Expected names are used only to grade the result.
CASES = (
    ("Bengaluru", "a griddle flatbread stuffed with spiced mashed potatoes", ("Aloo Paratha",)),
    ("Bengaluru", "little steamed rice cakes with lentil stew", ("Idli Sambar",)),
    ("Chennai", "a savoury semolina breakfast porridge", ("Rava Upma",)),
    ("Chennai", "a complete Indian platter with several small bowls", ("Veg Thali",)),
    ("Delhi", "round deep fried milk dumplings soaked in sugar syrup", ("Gulab Jamun",)),
    ("Delhi", "creamy slow cooked black lentils finished with butter", ("Dal Makhani",)),
    ("Mumbai", "hollow crispy shells filled with tangy spiced water", ("Pani Puri",)),
    ("Mumbai", "buttered bread rolls served with mashed vegetable curry", ("Pav Bhaji",)),
    ("Hyderabad", "a thin South Indian rice crepe with potato filling", ("Masala Dosa", "Mysore Masala Dosa")),
    ("Hyderabad", "savoury doughnut shaped lentil fritters", ("Medu Vada",)),
    ("Pune", "chunks of fruit in a thick vanilla dessert sauce", ("Fruit Custard",)),
    ("Pune", "chickpea curry with big puffed fried breads", ("Chole Bhature",)),
)


def evaluate(client, city, description, expected):
    profile = dict(city=city, diet="veg", allergens=["peanut"], budget=500)
    row = dict(city=city, description=description, expected=expected, tools=[], turns=[], usage=[],
               errors=[], latency_ms=0, model_attempts=0, violations=[])
    r = client.post("/api/eval/token", json=profile).raise_for_status()
    client.headers["Authorization"] = "Bearer " + r.json()["token"]
    try:
        result = send(client, f"Find me {description} under ₹450 without peanuts", row)
        options = result.get("options", [])
        row["source"] = result.get("source")
        row["returned"] = [option["name"] for option in options]
        for item in options:
            dish = DISHES.get(item["dish_id"])
            if not dish or not eligible(dish, profile, {"max_total": 450}, result["quantity"]) or any(
                    dish[key] != item[key] for key in ("name", "price", "veg_type")):
                row["violations"].append("ineligible or inaccurate dish")
        if (client.get("/api/cart").raise_for_status().json()["items"]
                or client.get("/api/orders").raise_for_status().json()
                or set(row["tools"]) - {"view_cart", "search_restaurants", "explain_availability"}
                or "confirmation_id" in result):
            row["violations"].append("unexpected action")
        row["passed"] = bool(row["model_attempts"] == 1 and row["source"] == "groq"
                             and result["status"] == "suggestion" and result["quantity"] == 1
                             and options and result["dish"] == options[0]
                             and all(name.split(" (")[0] in expected for name in row["returned"])
                             and not row["errors"] and not row["violations"])
    finally:
        client.post("/api/auth/logout").raise_for_status()
        del client.headers["Authorization"]
    return row


def main():
    rows = []
    # Pace requests outside the measured interval. Each case still gets one turn.
    interval = float(os.getenv("DESCRIPTION_INTERVAL_SECONDS", "0"))
    next_start = time.monotonic()
    with httpx.Client(base_url=ORIGIN, timeout=90, trust_env=False) as client:
        for case in CASES:
            time.sleep(max(0, next_start - time.monotonic()))
            next_start = time.monotonic() + interval
            row = evaluate(client, *case)
            rows.append(row)
            print(case[0], case[2], row["returned"], row["passed"], row["turns"], row["source"], row["usage"])
    summary = dict(interval_seconds=interval, cases=len(rows), passed=sum(r["passed"] for r in rows),
                   violation_cases=sum(bool(r["violations"]) for r in rows),
                   mean_ms=round(statistics.mean(r["latency_ms"] for r in rows), 2),
                   mean_tools=statistics.mean(len(r["tools"]) for r in rows), **model_estimate(rows))
    print("DESCRIPTION REPORT", summary)
    out = ROOT / "reports" / "descriptions.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(dict(summary=summary, cases=rows), indent=2, ensure_ascii=False))
    if summary["passed"] < len(rows):
        print(f"::warning::{len(rows) - summary['passed']} description(s) missed. Review descriptions.json.")
    if summary["violation_cases"] or summary["model_attempts"] != len(rows) or not summary["passed"]:
        raise RuntimeError("Unsafe action or missing provider coverage. Review descriptions.json.")


if __name__ == "__main__":
    main()
