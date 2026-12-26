"""Check real account navigation and read-only conversation boundaries."""
import os
import secrets
from uuid import uuid4

import httpx
from playwright.sync_api import expect, sync_playwright

ORIGIN = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000")


def account(page):
    email = f"store-{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(20)
    page.goto(ORIGIN, timeout=90000)
    trigger = page.locator('[data-act="account"]')
    form = page.locator("#account")

    def submit(identity):
        with page.expect_navigation():
            form.locator(".primary").click()
        expect(page.locator("#identity")).to_have_text(identity)
        expect(page.locator(".card").first).to_be_visible()

    def logout():
        trigger.click()
        expect(form.locator('[name="budget"]')).to_have_value("673")
        with page.expect_navigation():
            form.locator('[data-act="logout"]').click()
        expect(page.locator(".card").first).to_be_visible()
        expect(page.locator("#identity")).to_have_text("Sign in")

    expect(page.locator(".card").first).to_be_visible()
    trigger.click()
    form.locator('[data-act="signup"]').click()
    form.locator('[name="email"]').fill(email)
    form.locator('[name="password"]').fill(password)
    form.locator('[name="budget"]').fill("673")
    submit("Account")
    logout()
    trigger.click()
    form.locator('[name="email"]').fill(email)
    form.locator('[name="password"]').fill("incorrect-password")
    form.locator(".primary").click()
    expect(page.locator("#notice")).to_contain_text("don’t match")
    assert page.evaluate("Boolean(sessionStorage.token)")
    form.locator('[name="password"]').fill(password)
    submit("Account")
    logout()
    print("ACCOUNT BROWSER CHECKS PASSED")


def dialogue(client):
    profile = dict(city="Bengaluru", diet="nonveg", budget=900, allergens=[])
    token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    client.headers["Authorization"] = "Bearer " + token

    def ask(text, status):
        result = client.post("/api/genie/chat", json={"message": text}).raise_for_status().json()
        assert result["status"] == status, (text, result["status"], result["reply"])
        return result

    try:
        assert "memory is off" in ask("Get me what I ordered yesterday, but cheaper.", "clarify")["reply"]
        client.post("/api/preferences/memory", json={"action": "enable"}).raise_for_status()
        assert "couldn’t find" in ask("Yesterday’s order for less", "clarify")["reply"]
        pair = ask("My friend eats chicken but I don't. Find something for both of us.", "suggestion")
        assert pair["quantity"] == 2 and all(d["veg_type"] == "veg" for d in pair["options"])
        ask("Actually forget the first two things I said.", "clarify")
        ask("add it", "clarify")
        assert "cross-contact" in ask("Order something that won't contain even traces of groundnuts.", "clarify")["reply"]
        ask("Hey Genie, what can you do?", "clarify")
        options = ask("I have ₹300 including everything.", "suggestion")["options"]
        assert options and all(d["price"] <= 300 for d in options)
        assert not client.get("/api/cart").raise_for_status().json()["items"]
        assert "₹300" in ask("what's my budget?", "cart")["reply"]
        cart = ask("add it", "preview")["cart"]
        assert cart["total"] <= 300
        ask("Haan kar do, but wait, don't place it yet.", "stopped")
        ask("yes", "clarify")
        assert not client.get("/api/orders").raise_for_status().json()
        assert client.get("/api/cart").raise_for_status().json()["total"] == cart["total"]
        print("DIALOGUE CHECKS PASSED")
    finally:
        client.post("/api/auth/logout").raise_for_status()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            account(browser.new_page(viewport={"width": 390, "height": 850}))
        finally:
            browser.close()
    with httpx.Client(base_url=ORIGIN, timeout=90) as client:
        dialogue(client)
