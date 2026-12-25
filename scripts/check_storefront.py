"""Optional browser test using simulated orders on a seeded server."""
import os

from playwright.sync_api import expect, sync_playwright


def check(page):
    page.goto(os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000"), timeout=90000)
    cards = page.locator(".card")
    expect(cards.first).to_be_visible()
    for width in (1440, 390, 360, 320):
        page.set_viewport_size({"width": width, "height": 890})
        if page.evaluate("document.body.scrollWidth > innerWidth"):
            raise RuntimeError(f"Horizontal overflow at {width}px")
        if page.evaluate("Array.from(document.querySelectorAll('#filters button')).some(b=>b.scrollWidth>b.clientWidth+1)"):
            raise RuntimeError(f"Compressed filters at {width}px")

    def press(action):
        page.locator(f'[data-act="{action}"]').first.click()

    press("save")
    page.locator('[data-id="saved"]').click()
    expect(cards).to_have_count(1)
    page.locator('[data-id="saved"]').click()
    expect(cards.nth(1)).to_be_visible()
    page.fill("#query", "dosa")
    expect(page.locator("#heading")).to_have_text("Search results")
    cards.first.click()
    page.locator(".allergy-card summary").first.click()
    expect(page.locator(".allergy-card").first).to_contain_text("Cross-contact")
    press("bookmark")
    expect(page.locator("[data-act=bookmark]").first).to_have_attribute("aria-pressed", "true")
    press("close")
    press("bookmarks")
    expect(page.locator("#content")).to_contain_text("Recent searches")
    page.locator("#content [data-act=menu]").first.click()
    press("plus")
    expect(page.locator(".step")).to_be_visible()
    page.locator("#actions [data-act=cart]").click()
    press("preview")
    press("confirm")
    press("cancel")
    expect(page.locator("[data-act=reorder]")).to_be_visible()
    with page.expect_download() as download:
        press("receipt")
    assert "No payment collected" in open(download.value.path(), encoding="utf-8").read()
    press("close")

    press("profile")
    page.fill("[name=budget]", "3000")
    with page.expect_response(lambda r: "/api/restaurants?" in r.url):
        page.click("#account .primary")
    expect(page.locator("#heading")).to_have_text("Restaurants near you")
    page.fill("#ask input", "order fruit custard")
    page.click("#ask button")
    expect(page.locator("#summary")).to_contain_text("Fruit Custard")
    price = int(page.locator("#summary b").inner_text().strip("₹"))
    page.fill(".chatbar input", f"make it {2000 // price + 1}")
    page.click(".chatbar button")
    expect(page.locator("#summary b")).not_to_have_text(f"₹{price}")
    page.click("[data-id=yes]")
    expect(page.locator(".bubble").last).to_contain_text("exceeds")
    page.click("[data-id=yes]")
    expect(page.locator(".bubble").last).to_contain_text("Simulated order placed")
    expect(page.locator("#summary")).to_be_empty()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            tab = browser.new_page()
            tab.set_default_timeout(15000)
            expect.set_options(timeout=15000)
            check(tab)
            print("STOREFRONT CHECKS PASSED")
        finally:
            browser.close()
