"""Explain unmet catalogue requests independently of model and checkout behavior."""
import json
import re

from evaluate_genie import DISHES, ROOT, STORES, eligible, load


def audit(case):
    text = case["text"].casefold()
    profile = {"budget": 500, **case["profile"]}
    count = re.search(r"\border (\d+) ", text)
    portions = int(count[1]) if count else 2 if "for two" in text else 1
    store = re.search(r"order from (.+?),", text)
    if store:
        target = store[1]
        candidates = [d for d in DISHES.values() if STORES[d["restaurant_id"]]["name"].casefold() == target]
    elif "dessert" in text:
        target = "Desserts"
        candidates = [d for d in DISHES.values() if STORES[d["restaurant_id"]]["cuisine"] == target]
    elif "biryani" in text:
        target = "paneer biryani" if "paneer" in text else "chicken biryani"
        candidates = [d for d in DISHES.values() if target in d["name"].casefold()]
    else:
        return None
    local = [d for d in candidates if STORES[d["restaurant_id"]]["city"] == profile["city"]]
    valid = [d for d in local if eligible(d, profile, case["expect"], portions)]
    return dict(id=case["id"], city=profile["city"], requested=target, portions=portions,
                catalogue_rows=len(candidates), city_rows=len(local), eligible_rows=len(valid))


if __name__ == "__main__":
    results = [row for case in load("intents") if (row := audit(case))]
    path = ROOT / "reports" / "availability.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for row in results:
        if not row["eligible_rows"]:
            print(row["id"], row["city"], row["requested"], "local matches:", row["city_rows"])
