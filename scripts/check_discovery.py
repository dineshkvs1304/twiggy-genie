"""Check discovery and stale edits against the local simulated store."""
import os
import re

from playwright.sync_api import expect, sync_playwright


def exercise(page):
    page.goto("http://127.0.0.1:8000/")
    page.set_default_timeout(12000)

    def press(action):
        page.locator(f'[data-act="{action}"]').first.click()

    page.click('[data-id="dishes"]')
    tiles = page.locator(".dish-tile")
    expect(tiles).to_have_count(12)
    press("more")
    expect(tiles).to_have_count(24)
    page.fill("#query", "dosa")
    expect(page.locator("#heading")).to_have_text("Search results")
    expect(tiles.first).to_contain_text(re.compile("dosa", re.I))
    press("plus")
    expect(page.locator("#basket")).to_contain_text("View cart")
    page.click("#basket")
    press("clear")
    page.click("#actions [data-act=cart]")
    expect(page.locator("#content .step span")).to_have_text("1")
    press("clear")
    press("empty")
    expect(page.locator("#content")).to_contain_text("empty")
    press("close")
    page.fill("#query", "")
    expect(page.locator("#heading")).to_have_text("Restaurants near you")
    page.click('[data-id="restaurants"]')
    press("menu")
    page.fill("#find", "zzzz")
    expect(page.locator("#menu-list .empty")).to_be_visible()
    page.fill("#find", "")
    page.select_option("#by", "price")
    press("mild")
    for info in page.locator("#menu-list .details").all_inner_texts():
        assert re.search(r"Spice [012]/5", info)
    press("mild")
    press("affordable")
    prices = [int(t.split()[0][1:]) for t in page.locator("#menu-list strong").all_inner_texts()]
    assert len(prices) > 1 and prices == sorted(prices) and max(prices) <= 500
    press("affordable")
    page.locator('#menu-list [data-act="plus"]').last.click()
    expect(page.locator(".step")).to_be_visible()
    page.click("#actions [data-act=cart]")
    press("cheaper")
    expect(page.locator('[data-act="replace"]').first).to_be_visible()
    # Simulate a second client clearing this same guest cart.
    page.evaluate("""async () => {
      const {api}=await import('/api.js');
      const cart=await api('cart');
      await api('cart?expected_version='+cart.version,'DELETE');
    }""")
    press("replace")
    expect(page.locator("#notice")).to_contain_text("STALE CART")
    expect(page.locator("#content")).to_contain_text("empty")
    press("close")

    press("menu")
    page.select_option("#by", "price")
    page.locator('#menu-list [data-act="plus"]').last.click()
    expect(page.locator(".step")).to_be_visible()
    page.click("#actions [data-act=cart]")
    press("cheaper")
    expected = page.locator(".line strong").first.inner_text().split()[-1]
    press("replace")
    expect(page.locator(".budget b")).to_contain_text(expected + " of")
    expect(page.locator("#content .step span")).to_have_text("1")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            exercise(browser.new_page(viewport={"width": 360, "height": 800}))
            print("DISCOVERY CHECKS PASSED")
        finally:
            browser.close()
