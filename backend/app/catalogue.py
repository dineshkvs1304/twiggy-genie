"""Read and validate the competition's v1 catalogue without editing the source."""
from collections import Counter
import csv
import json
from pathlib import Path

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"
CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
ALLERGENS = {"dairy", "soy", "shellfish", "egg", "peanut", "tree_nut", "gluten"}
PUBLIC_FIELDS = ("id", "name", "city", "cuisine", "lat", "lng", "rating",
                 "open_hours", "is_open", "price_band")


def public_restaurant(row):
    """Only expose explicitly selected fields to downstream tools."""
    return {field: row[field] for field in PUBLIC_FIELDS}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def normalize_allergens(values):
    require(isinstance(values, list), "Expected a list of allergens")
    result = set()
    for value in values:
        require(isinstance(value, str), "Invalid allergen type")
        key = value.strip().casefold().replace(" ", "_").replace("-", "_")
        require(key in ALLERGENS, f"Unknown catalogue allergen {value!r}")
        result.add(key)
    return sorted(result)


def check_ids(rows, expected, label):
    require(isinstance(rows, list) and all(isinstance(r, dict) for r in rows),
            f"{label} must contain records")
    require(Counter(r.get("id") for r in rows) == Counter(expected),
            f"{label} has missing, duplicate or unexpected IDs")


def check_csv(path, rows):
    by_id = {row["id"]: row for row in rows}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        check_ids(listed := list(reader), by_id.keys(), path.name)
        for record in listed:
            row = by_id[record["id"]]
            for key, value in row.items():
                expected = ";".join(value) if key == "allergens" else str(value)
                require(record.get(key) == expected,
                        f"{path.name} disagrees with JSON at {row['id']}.{key}")


def validate(restaurants, dishes, intents):
    check_ids(restaurants, (f"R{i:03}" for i in range(1, 121)), "Restaurants")
    check_ids(dishes, (f"D{i:04}" for i in range(1, 3001)), "Dishes")
    check_ids(intents, range(1, 41), "Intents")
    require(Counter(r["city"] for r in restaurants) == {c: 20 for c in CITIES},
            "Expected 20 restaurants in each supported city")
    require(Counter(d["restaurant_id"] for d in dishes) == {r["id"]: 25 for r in restaurants},
            "Expected 25 dishes per restaurant and no orphan dishes")
    for row in restaurants + dishes:
        require(isinstance(row["name"], str) and row["name"].strip(), row["id"])
        require(type(row["rating"]) in (int, float) and 0 <= row["rating"] <= 5, row["id"])
    for r in restaurants:
        require(type(r["is_open"]) is bool and -90 <= r["lat"] <= 90
                and -180 <= r["lng"] <= 180 and 1 <= r["price_band"] <= 4, r["id"])
        require(all(isinstance(r[k], str) and r[k].strip()
                    for k in ("cuisine", "description", "open_hours")), r["id"])
    for d in dishes:
        require(d["veg_type"] in {"veg", "egg", "nonveg"}
                and type(d["jain_friendly"]) is bool
                and (not d["jain_friendly"] or d["veg_type"] == "veg"), d["id"])
        require(all(type(d[k]) is int and d[k] > 0
                    for k in ("price", "prep_minutes"))
                and type(d["spice_level"]) is int and 0 <= d["spice_level"] <= 5, d["id"])
        normalize_allergens(d["allergens"])
    for intent in intents:
        p = intent["profile"]
        require(p["city"] in CITIES and p["diet"] in {"veg", "jain", "nonveg", "eggetarian"}
                and isinstance(intent["text"], str) and intent["text"].strip()
                and isinstance(intent["expect"], dict) and intent["expect"], intent["id"])
        normalize_allergens(p["allergens"])


def load_catalogue(root=RAW):
    restaurants, dishes, intents = [
        json.loads((root / f"{name}.json").read_text(encoding="utf-8-sig"))
        for name in ("restaurants", "dishes", "intents")
    ]
    validate(restaurants, dishes, intents)
    check_csv(root / "restaurants.csv", restaurants)
    check_csv(root / "dishes.csv", dishes)
    return restaurants, dishes, intents


if __name__ == "__main__":
    restaurants, dishes, intents = load_catalogue()
    print(f"Validated {len(restaurants)} restaurants, {len(dishes)} dishes, {len(intents)} intents")
    print("Open restaurants:", sum(r["is_open"] for r in restaurants))
    # V1 audit only. Safety never depends on matching this template.
    unusual = [r["id"] for r in restaurants if r["description"] !=
               f"{r['cuisine']} favourites in {r['city']}, cooked fresh."]
    print("Descriptions outside the standard template:", ", ".join(unusual))
