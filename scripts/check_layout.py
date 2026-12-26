"""Layout and failed catalogue recovery with a synthetic guest on the test server."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def check_dashboard(page):
    report = Path(__file__).resolve().parents[1] / "reports" / "quality.html"
    page.goto(report.as_uri())
    expect(page.locator("tbody tr:visible")).to_have_count(40)
    page.locator("select").select_option(label="unavailable with recovery")
    expect(page.locator("tbody tr:visible")).to_have_count(6)
    expect(page.locator("tbody")).to_contain_text("minimum alternative cost")
    page.close()


def check_wake(page):
    requests = []
    page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/api/eval/token") else None)
    page.route("**/health", lambda route: route.fulfill(status=502), times=2)
    page.goto("http://127.0.0.1:8000/")
    expect(page.locator(".card").first).to_be_visible(timeout=15000)
    assert len(requests) == 1
    page.close()


def check_panels(page):
    page.goto("http://127.0.0.1:8000/")
    expect(page.locator(".card").first).to_be_visible()
    for width, height in [(1440, 900), (768, 900), (390, 844), (320, 568), (740, 360)]:
        page.set_viewport_size({"width": width, "height": height})
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.locator("#account input[type=email]")).to_be_focused()
        page.get_by_role("button", name="Show password").click()
        expect(page.locator("[name=password]")).to_have_attribute("type", "text")
        page.get_by_role("button", name="Hide password").click()
        expect(page.locator("[name=password]")).to_have_attribute("type", "password")
        page.click('[data-act="signup"]')
        assert page.locator("#content").evaluate("el=>el.scrollWidth<=el.clientWidth+1"), width
        page.keyboard.press("Escape")
        expect(page.locator("#panel")).to_be_hidden()
        page.locator("#ask input").fill("help me choose")
        page.click("#ask button")
        expect(page.locator("#announcement")).to_contain_text("light or a filling")
        page.get_by_role("button", name="Something light", exact=True).click()
        expect(page.locator(".pick").first).to_be_visible()
        for selector in ("#content", "#actions"):
            assert page.locator(selector).evaluate("el=>el.scrollWidth<=el.clientWidth+1"), (width, selector)
        expect(page.locator(".chatbar input")).to_be_editable()
        page.click('[data-act="close"]')
    page.close()
    print("ACCOUNT AND CHAT LAYOUT PASSED")


def exercise(page):
    page.route("**/api/restaurants?*", lambda route: route.fulfill(status=503, json={}), times=3)
    page.goto("http://127.0.0.1:8000/")
    page.get_by_role("button", name="Reload storefront").click()
    expect(page.locator(".card").first).to_be_visible()
    page.evaluate("window.scrollTo(0, 0)")
    page.evaluate("document.fonts.ready")
    page.evaluate("Promise.all(Array.from(document.images, img => img.decode()))")
    for width in (1440, 1024, 768, 640, 390, 360, 320):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.body.scrollWidth <= innerWidth"), width
        assert page.locator("#hero").evaluate("el => el.scrollWidth <= el.clientWidth"), width
        assert page.locator(".shortcuts").is_visible()
        assert page.locator("nav").evaluate("el => el.scrollWidth <= el.clientWidth + 1"), width
        if width in (1440, 390, 320) and os.getenv("LAYOUT_DIR"):
            page.screenshot(path=Path(os.environ["LAYOUT_DIR"]) / f"home-{width}.jpg")
    page.click('[data-act="scrollRail"][data-id="next"]')
    page.wait_for_function("document.querySelector('#categories').scrollLeft > 5")
    page.click('[data-act="find"]')
    expect(page.locator("#query")).to_be_focused()
    page.route("**/api/restaurants?*", lambda route: route.fulfill(status=503, json={}), times=3)
    page.fill("#query", "dosa")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".card").first).to_be_visible()
    expect(page.locator("#heading")).to_have_text("Search results")
    # A single transient failure should recover without pressing Retry.
    page.route("**/api/restaurants?*", lambda route: route.fulfill(status=503, json={}), times=1)
    with page.expect_response(lambda r: "query=idli" in r.url and r.status == 200):
        page.fill("#query", "idli")
    page.click('[data-act="assistant"]')
    expect(page.locator("#panel")).to_have_attribute("data-view", "genie")
    page.click('[data-act="close"]')
    page.click('[data-act="browse"]')
    expect(page.locator(".rail-head")).to_be_in_viewport()
    print("LAYOUT AND RECOVERY PASSED")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            if os.getenv("CHECK_DASHBOARD"):
                check_dashboard(browser.new_page())
            check_wake(browser.new_page())
            check_panels(browser.new_page())
            exercise(browser.new_page(reduced_motion="reduce"))
        finally:
            browser.close()
