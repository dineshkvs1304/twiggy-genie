"""Exercise the recommendation UI with a new simulated guest."""
import os

from playwright.sync_api import expect, sync_playwright


def check(page):
    page.goto(os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000"), timeout=90000)
    expect(page.locator(".card").first).to_be_visible()
    page.fill("#ask input", "show me dosa")
    page.click("#ask button")
    cards = page.locator(".pick")
    expect(cards).to_have_count(3)
    expect(page.locator("#summary")).to_be_empty()
    page.locator(".activity summary").last.click()
    expect(page.locator(".activity").last).to_contain_text("search restaurants")
    page.locator(".activity summary").last.click()
    assert page.locator("#content").evaluate("el=>el.scrollWidth<=el.clientWidth")
    if os.getenv("GENIE_SCREENSHOT"):
        page.locator("#panel").screenshot(path=os.environ["GENIE_SCREENSHOT"])
    dish = cards.nth(1).locator("h3").inner_text()
    cards.nth(1).locator("button").click()
    expect(page.locator("#summary")).to_contain_text(dish)
    expect(cards).to_have_count(0)
    expect(page.locator(".decision")).to_be_visible()
    page.click('[data-id="no"]')
    expect(page.locator(".bubble").last).to_contain_text("Checkout stopped")
    expect(page.locator("#summary")).to_contain_text(dish)
    page.fill(".chatbar input", "yes")
    page.click(".chatbar button")
    expect(page.locator(".bubble").last).to_contain_text("no active preview")
    expect(page.locator(".decision")).to_have_count(0)


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            check(browser.new_page(viewport={"width": 390, "height": 900}))
            print("GENIE UI CHECKS PASSED")
        finally:
            browser.close()
