"""Verify opt-in memory through the storefront and live MCP with a disposable guest."""
import os
from time import monotonic, sleep

from playwright.sync_api import expect, sync_playwright


ORIGIN = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000").rstrip("/")


def check(page):
    page.goto(ORIGIN + "/", timeout=90000)
    expect(page.locator(".card").first).to_be_visible()
    page.click('[data-act="personal"]')
    expect(page.locator(".memory")).to_contain_text("Off")
    page.click('[data-id="enable"]')
    expect(page.locator(".memory")).to_contain_text("On")
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator("#panel")).to_be_hidden()
    page.fill("#ask input", "order fruit custard")
    page.click("#ask button")
    page.click('.decision [data-id="yes"]')
    expect(page.locator(".bubble").last).to_contain_text("Simulated order placed")
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator("#panel")).to_be_hidden()
    print("Waiting for simulated delivery (about 40 seconds)...", flush=True)
    deadline = monotonic() + 65
    while monotonic() < deadline:
        status = page.evaluate("""async () => {
          const {api}=await import('/api.js');
          return (await api('orders'))[0]?.status;
        }""")
        if status == "DELIVERED":
            break
        sleep(2)
    else:
        raise RuntimeError("Order did not reach delivery")
    page.click('[data-act="personal"]')
    expect(page.locator(".usual")).to_contain_text("Fruit Custard")
    usual_name = page.locator(".usual h3").inner_text().split(" × ", 1)[1]
    assert usual_name not in page.locator("#content .line strong").all_inner_texts()
    if os.getenv("MEMORY_SCREENSHOT"):
        page.locator("#panel").screenshot(path=os.environ["MEMORY_SCREENSHOT"])
    page.click('.usual button')
    expect(page.locator(".decision")).to_be_visible()
    expect(page.locator("#summary")).to_contain_text("Fruit Custard")
    expect(page.locator(".activity").last).to_contain_text("get recommendations")
    page.click('.decision [data-id="no"]')
    expect(page.locator(".bubble").last).to_contain_text("Checkout stopped")
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator("#panel")).to_be_hidden()
    page.click('#basket')
    page.click('[data-act="clear"]')
    page.click('[data-act="empty"]')
    expect(page.locator("#content")).to_contain_text("empty")
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator("#panel")).to_be_hidden()
    page.click('[data-act="personal"]')
    page.click('[data-id="pause"]')
    expect(page.locator(".memory")).to_contain_text("Off")
    expect(page.locator(".usual")).to_have_count(0)
    page.click('[data-id="enable"]')
    expect(page.locator(".usual")).to_be_visible()
    page.click('[data-act="forget"]')
    page.click('[data-id="clear"]')
    expect(page.locator(".memory")).to_be_visible()
    expect(page.locator(".usual")).to_have_count(0)
    assert page.evaluate("async()=> (await (await import('/api.js')).api('orders')).length") == 1


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            check(browser.new_page(viewport={"width": 390, "height": 860}))
            print("MEMORY CHECKS PASSED")
        finally:
            browser.close()
