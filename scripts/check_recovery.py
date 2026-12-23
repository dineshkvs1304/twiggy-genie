"""Follow up on unavailable sample requests. Never change the original eval score."""
import json
import os

import httpx

from evaluate_genie import DISHES, ROOT, eligible, load


def check(condition, explanation):
    if not condition:
        raise RuntimeError(explanation)


def exercise(case, base):
    profile = {"budget": 500, **case["profile"]}
    with httpx.Client(base_url=base, trust_env=False, timeout=60) as client:
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token

        def ask(message):
            return client.post("/api/genie/chat", json={"message": message}).raise_for_status().json()

        def untouched():
            check(not client.get("/api/cart").raise_for_status().json()["items"], "Unexpected cart edit")
            check(not client.get("/api/orders").raise_for_status().json(), "Unexpected order")

        try:
            first = ask(case["text"])
            check(first["status"] == "no_match" and first.get("can_retry"), "Expected opt-in")
            untouched()
            result = ask("show alternatives")
            untouched()
            qty = 10 if case["id"] == 5 else 2 if "for two" in case["text"] else 1
            if result["status"] == "no_match":
                check(not any(eligible(d, profile, case["expect"], qty) for d in DISHES.values()),
                      "Eligible alternative overlooked")
                return "No feasible replacement within limits"
            check(result["status"] == "suggestion" and result["source"] == "alternative",
                  "Alternative must be labelled")
            check(result["quantity"] == qty and result["options"], "Wrong quantity")
            for item in result["options"]:
                check(eligible(DISHES[item["dish_id"]], profile, case["expect"], qty), "Unsafe choice")
            preview = ask("add it")
            check(preview["status"] == "preview", "Expected preview")
            cart = preview["cart"]
            check(cart["item_count"] == qty and cart["items"][0]["dish_id"] == result["dish"]["dish_id"],
                  "Unexpected preview")
            check(cart["total"] <= case["expect"].get("max_total", profile["budget"]), "Over budget")
            check(not client.get("/api/orders").raise_for_status().json(), "Order without consent")
            return f'Alternative previewed for INR {cart["total"]}'
        finally:
            client.post("/api/auth/logout").raise_for_status()


def main():
    base = "http://127.0.0.1:" + str(int(os.getenv("TWIGGY_TEST_PORT", "8000")))
    rows = []
    for case in load("intents"):
        if case["id"] in {5, 6, 15, 20, 29, 34}:
            outcome = exercise(case, base)
            rows.append({"id": case["id"], "follow_up": outcome})
            print(case["id"], outcome, flush=True)
    check(len(rows) == 6, "Unexpected dataset")
    path = ROOT / "reports/recovery.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print("6 RECOVERY CHECKS PASSED")


if __name__ == "__main__":
    main()
