"""Local streaming demo, integration checks and optional live Groq probe."""
import argparse
import json

import httpx

PATH = "/api/genie/stream"


def require(cond, reason):
    if not cond:
        raise RuntimeError(reason)


def send(client, message, expected=None):
    print("You >", message)
    text, trace, active, validated = "", [], None, False
    with client.stream("POST", PATH, json={"message": message}) as response:
        response.raise_for_status()
        require(response.headers["content-type"].startswith("text/event-stream"), "Wrong content type")
        for line in response.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            if not line.startswith("data: "):
                continue
            require("confirmation_id" not in line and client.headers["Authorization"][7:] not in line,
                    "Sensitive data in stream")
            data = json.loads(line[6:])
            if event == "tool_start":
                require(active is None, "Unexpected overlapping calls")
                active = data["tool"]
                print("  Calling", active, flush=True)
            elif event == "tool_end":
                require(active == data["tool"], "Tool mismatch")
                trace.append(data)
                print("  ", "OK" if data["ok"] else "Blocked", data["ms"], "ms")
                active = None
            elif event == "model_start":
                print("  Calling Groq", flush=True)
            elif event == "model_end":
                validated = data["validated"]
                print("  Groq returned a validated search" if validated else "  Groq search unavailable")
            elif event == "delta":
                text += data["text"]
                print(data["text"], end="", flush=True)
            elif event == "error":
                raise RuntimeError(data["message"])
            elif event == "done":
                print()
                require(text == data["reply"] and trace == data["trace"] and active is None,
                        "Stream did not match final response")
                require(not expected or data["status"] == expected, "Expected " + str(expected))
                return data, validated
    raise RuntimeError("Incomplete stream. Check orders before retrying.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["check", "chat", "groq"], nargs="?", default="check")
    mode = parser.parse_args().mode
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60, trust_env=False) as client:
        require(client.post(PATH, json={"message": "yes"}).status_code == 401, "Missing auth gate")
        profile = dict(city="Bengaluru", diet="veg", allergens=["peanut"], budget=3000)
        token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        try:
            if mode == "chat":
                while True:
                    message = input("\nMessage (exit to quit) > ").strip()
                    if message == "exit":
                        break
                    if message:
                        send(client, message)
            elif mode == "groq":
                result, validated = send(client, "Could you look up a dosa for my breakfast please?")
                require(validated, "No validated Groq response. Check the server key, quota and model support.")
                require(result.get("source") == "groq" and result["status"] == "suggestion",
                        "Model responded but no menu suggestion matched")
                require(all(t["tool"] in {"view_cart", "search_restaurants"} for t in result["trace"]),
                        "Unexpected commerce write")
                print("GROQ CHECK PASSED")
            else:
                send(client, "something nice", "clarify")
                result, _ = send(client, "order spicy food under 300", "preview")
                require(result["cart"]["total"] <= 300, "Budget exceeded")
                require([t["tool"] for t in result["trace"]] ==
                        ["view_cart", "search_restaurants", "add_to_cart", "preview_order"], "Wrong path")
                send(client, "no", "stopped")
                send(client, "yes", "clarify")
                send(client, "preview", "preview")
                send(client, "yes", "placed")
                send(client, "yes", "clarify")
                send(client, "track my order", "order")
                print("STREAM CHECKS PASSED")
        finally:
            client.post("/api/auth/logout")


if __name__ == "__main__":
    main()
