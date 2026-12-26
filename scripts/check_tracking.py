"""Exercise authenticated SSE in a browser, including a lost connection."""
import os

from playwright.sync_api import expect, sync_playwright


ORIGIN = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000").rstrip("/")


def send(page, message):
    # Results can render before the concurrent cart read finishes.
    expect(page.locator("main")).not_to_have_attribute("inert", "")
    page.fill("#ask input", message)
    page.click("#ask button")
    expect(page.locator("#panel")).to_have_attribute("data-view", "genie")
    expect(page.locator(".bubble.mine").last).to_have_text(message)
    expect(page.locator("#panel")).not_to_have_attribute("aria-busy", "true", timeout=55000)
    expect(page.locator(".decision")).to_be_visible()
    page.click('.decision [data-id="yes"]')
    expect(page.locator("#chat-delivery")).to_be_visible()


def check(page):
    events = []
    page.on("request", lambda r: events.append(r.url) if r.url.endswith("/events") else None)
    page.add_init_script("""
        const original = window.fetch;
        let interrupted = false;
        window.fetch = async (...args) => {
          const response = await original(...args);
          if (!interrupted && String(args[0]).endsWith('/events')) {
            interrupted = true;
            const reader = response.body.getReader();
            const {value} = await reader.read();
            await reader.cancel();
            return new Response(value, {headers: response.headers});
          }
          return response;
        };
    """)
    page.goto(ORIGIN + "/", timeout=90000)
    expect(page.locator(".card").first).to_be_visible()
    send(page, "order fruit custard")
    tracker = page.locator("#chat-delivery")
    expect(tracker.locator(".connection")).to_have_text("Live")
    assert len(events) >= 2, "Expected an automatic reconnect"
    expect(tracker.locator(".eta")).to_contain_text("s left")
    print("Reconnected. Watching one full simulated delivery...", flush=True)
    for stage in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        expect(tracker).to_have_attribute("data-status", stage, timeout=22000)
        if stage == "PREPARING" and os.getenv("TRACKING_SCREENSHOT"):
            page.locator("#panel").screenshot(path=os.environ["TRACKING_SCREENSHOT"])
    expect(tracker.locator("li.passed")).to_have_count(5)
    expect(tracker.locator(".connection")).to_have_text("Final")
    page.click('[data-act="close"]')
    send(page, "order fruit custard")
    expect(tracker.locator(".connection")).to_have_text("Live")
    # A second client cancels the order while the chat stays open.
    await_status = page.evaluate("""async()=>{
      const {api}=await import('/api.js');
      const rows=await api('orders');
      if (rows.length!==2) throw Error('Unexpected order count');
      return (await api('orders/'+rows[0].order_id+'/cancel','POST',{})).status;
    }""")
    assert await_status == "CANCELLED"
    expect(tracker).to_have_attribute("data-status", "CANCELLED")
    page.click('[data-act="close"]')
    page.click('[data-act="orders"]')
    expect(page.locator('[data-status="CANCELLED"]')).to_have_count(1)
    expect(page.locator('[data-status="DELIVERED"]')).to_have_count(1)
    expect(page.locator('[data-act="cancel"]')).to_have_count(0)
    assert page.evaluate("document.body.scrollWidth <= innerWidth")


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            check(browser.new_page(viewport={"width": 390, "height": 900}))
            print("TRACKING CHECKS PASSED")
        finally:
            browser.close()
