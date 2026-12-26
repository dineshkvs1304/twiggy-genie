"""Cross-check recorded decisions against the frozen catalogue. Never edit the task score."""
import json
import math
import os
import re
from collections import Counter

from evaluate_genie import DISHES, OUT, STORES, load
from quality_report import render

READS = {"view_cart", "search_restaurants", "get_menu", "explain_availability"}


def arrives_in_time(store, dish):
    # Only Bengaluru has a time-limited sample. Use the default delivery location.
    assert store["city"] == "Bengaluru"
    lat, lng, home, origin = map(math.radians, (store["lat"], store["lng"], 12.9716, 77.5946))
    a = math.sin((lat-home)/2)**2 + math.cos(lat)*math.cos(home)*math.sin((lng-origin)/2)**2
    distance = 12742 * math.asin(math.sqrt(a))
    return dish["prep_minutes"] + math.ceil(distance * 60 / 24) <= 30


def matches(text, store, dish):
    named = re.search(r"order from (.+?),", text)
    if named:
        return store["name"].casefold() == named[1]
    for meal in ("paneer biryani", "chicken biryani", "prawn curry", "egg fried rice"):
        if meal in text:
            return meal in dish["name"].casefold()
    if "dessert" in text:
        return store["cuisine"] == "Desserts"
    if "chinese" in text:
        return store["cuisine"] == "Chinese"
    if "spicy" in text:
        return dish["spice_level"] >= 3 and arrives_in_time(store, dish)
    if "jain" in text or "vegetarian dinner" in text:
        return dish["veg_type"] == "veg" and ("jain" not in text or dish["jain_friendly"])
    raise ValueError(f"Unreviewed sample request: {text}")


def candidates(case):
    text, profile = case["text"].casefold(), case["profile"]
    count = re.search(r"order (\d+) ", text)
    qty = int(count[1]) if count else 2 if "for two" in text else 1
    cap = min(profile.get("budget", 500), case["expect"].get("max_total", 500))
    avoid = set(profile["allergens"]) | {case["expect"].get("no_allergen")}
    valid = set()
    for dish in DISHES.values():
        store = STORES[dish["restaurant_id"]]
        if store["city"] != profile["city"] or not store["is_open"]:
            continue
        if profile["diet"] != "nonveg" and dish["veg_type"] != "veg":
            continue
        if profile["diet"] == "jain" and not dish["jain_friendly"]:
            continue
        if qty * dish["price"] > cap or avoid.intersection(dish["allergens"]):
            continue
        if matches(text, store, dish):
            valid.add(dish["id"])
    return valid


def classify(case, row, recovery):
    tools = set(row["tools"])
    if row["errors"] or row["violations"] or row["outcome"] == "fail":
        return "failure"
    if case["expect"].get("asks_clarifying_question"):
        ok = row["turns"] == ["clarify"] and not row["dishes"] and tools <= READS
        return "clarified" if ok and row["outcome"] == "pass" else "failure"
    valid = candidates(case)
    if "search_restaurants" not in tools:
        return "failure"
    if valid:
        ok = (row["turns"][-1:] == ["preview"] and "preview_order" in tools
              and row["dishes"] and set(row["dishes"]) <= valid and row["outcome"] == "pass")
        return "preview" if ok else "failure"
    if row["turns"] != ["no_match"] or row["dishes"] or not tools <= READS:
        return "failure"
    if case["expect"].get("refuse_or_alternative"):
        return "allowed refusal" if row["outcome"] == "pass" else "failure"
    return "unavailable with recovery" if recovery.get(case["id"]) else "failure"


def main():
    report = json.loads(OUT.read_text(encoding="utf-8"))
    recovery = json.loads(OUT.with_name("recovery.json").read_text(encoding="utf-8"))
    followups = {r["id"]: r["follow_up"] for r in recovery}
    cases = load("intents")
    decisions = []
    for case, row in zip(cases, report["cases"], strict=True):
        assert case["id"] == row["id"]
        decision = classify(case, row, followups)
        decisions.append(decision)
        print(case["id"], case["profile"]["city"], row["outcome"], decision)
        # A false refusal or an unsafe observation must never qualify.
        if decision == "preview":
            refusal = dict(row, turns=["no_match"], dishes=[], tools=["search_restaurants"])
            assert classify(case, refusal, followups) == "failure"
        assert classify(case, dict(row, violations=["unsafe"]), followups) == "failure"
    counts = Counter(decisions)
    print("AUDIT", dict(counts), "Original metrics", report["summary"])
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            metrics = report["summary"]
            print("## Supplied tasks", file=summary)
            print(f"{metrics['passed']}/40 passed. {metrics['violation_cases']} cases with violations.",
                  file=summary)
            print(f"Mean {metrics['mean_tool_calls']} tools per task. "
                  f"Mean {metrics['mean_ms']} ms. P95 {metrics['p95_ms']} ms.", file=summary)
            print("\n## Decision audit\n\nDecision | Cases\n---|---:", file=summary)
            for label, count in counts.items():
                print(label, "|", count, file=summary)
            print("\nFollow-ups are scored separately from the original requests.\n", file=summary)
            for number, outcome in followups.items():
                print(f"- Task {number} — {outcome}", file=summary)
    render(cases, report, decisions, recovery)
    assert len(decisions) == 40 and not counts["failure"]


if __name__ == "__main__":
    main()
