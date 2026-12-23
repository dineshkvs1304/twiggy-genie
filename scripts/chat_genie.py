"""Try Genie against a local simulated shop without copying tokens."""
import httpx


def main():
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=60) as client:
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=3000)
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        print("Bengaluru | Vegetarian | No peanuts | INR 3000 | Simulated orders | Type exit to end")
        try:
            while True:
                message = input("You > ").strip()
                if message.lower() == "exit":
                    break
                if not message:
                    continue
                response = client.post("/api/genie/chat", json={"message": message})
                if response.is_error:
                    print(response.status_code, "Check cart and order history before retrying.")
                    continue
                data = response.json()
                print("Genie >", data["reply"])
                print(" -> ".join(f'{t["tool"]} ({t["ms"]} ms)' for t in data["trace"]))
        finally:
            client.post("/api/auth/logout")


if __name__ == "__main__":
    main()
