"""Two independent browser sessions and a real simulated checkout."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import httpx
from playwright.sync_api import expect, sync_playwright


ORIGIN = os.getenv("TWIGGY_TEST_ORIGIN", "http://127.0.0.1:8000").rstrip("/")


def concurrent_edits():
    """Race two writes based on the same revision, then retry the stale one."""
    with httpx.Client(base_url=ORIGIN + "/api/", timeout=30, trust_env=False) as client:
        def identity():
            token = client.post("eval/token", json={"city": "Bengaluru", "diet": "veg",
                                "allergens": [], "budget": 500}).raise_for_status().json()["token"]
            return {"Authorization": "Bearer " + token}

        users = [identity(), identity()]
        try:
            draft = client.post("groups", headers=users[0]).raise_for_status().json()
            joined = client.post("groups/join", headers=users[1],
                                 json={"invite": draft["invite"]}).raise_for_status().json()
            url = f"groups/{draft['id']}/items"
            payload = dict(dish_id="D0009", quantity=1, version=joined["version"])
            barrier = Barrier(2)

            def write(headers):
                barrier.wait(timeout=10)
                return client.put(url, headers=headers, json=payload)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(write, users))
            statuses = [r.status_code for r in results]
            assert sorted(statuses) == [200, 409], statuses
            stale = statuses.index(409)
            assert results[stale].json()["error"] == "STALE_GROUP"
            payload["version"] = results[1-stale].json()["version"]
            final = client.put(url, headers=users[stale], json=payload).raise_for_status().json()
            assert final["total"] == 456 and len(final["people"]) == 2
            print("CONCURRENT EDITS PASSED")
        finally:
            for headers in users:
                client.post("auth/logout", headers=headers)


def press(page, action):
    page.locator(f'[data-act="{action}"]').first.click()


def check(host, guest):
    host.goto(ORIGIN + "/", timeout=90000)
    expect(host.locator(".card").first).to_be_visible()
    press(host, "groups")
    press(host, "createGroup")
    link = host.locator("#invite").input_value()
    guest.goto(link)
    expect(guest.locator("#join-link")).to_have_value(link)
    assert "#join=" not in guest.url
    press(guest, "joinGroup")
    expect(guest.locator("#group-board")).to_contain_text("Guest 1")
    expect(guest.locator("#invite")).to_have_count(0)
    press(guest, "groupFood")
    guest.fill("#group-search", "fruit custard")
    press(guest, "groupPlus")
    expect(guest.locator("#group-results .step").first).to_be_visible()
    press(guest, "groupBack")
    expect(guest.locator("#group-board")).to_contain_text("Fruit Custard")
    expect(guest.locator('[data-act="groupPreview"]')).to_have_count(0)
    expect(host.locator("#group-board")).to_contain_text("Fruit Custard")
    press(host, "groupFood")
    host.fill("#group-search", "dosa")
    press(host, "groupPlus")
    expect(host.locator("#group-results .step").first).to_be_visible()
    press(host, "groupBack")
    expect(host.locator("#group-board")).to_contain_text("Dosa")
    expect(guest.locator("#group-board")).to_contain_text("Dosa")
    if os.getenv("GROUP_SCREENSHOT"):
        guest.locator("#panel").screenshot(path=os.environ["GROUP_SCREENSHOT"])
    press(host, "groupPreview")
    press(host, "groupConfirm")
    for page in [host, guest]:
        expect(page.locator("#actions")).to_contain_text("Order placed")
        expect(page.locator("#count")).to_have_text("0")
        assert page.evaluate("document.body.scrollWidth <= innerWidth")
    for page, count in [(host, 1), (guest, 0)]:
        assert page.evaluate("async()=> (await (await import('/api.js')).api('orders')).length") == count


if __name__ == "__main__":
    concurrent_edits()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            expect.set_options(timeout=20000)
            check(browser.new_page(), browser.new_page(viewport={"width": 390, "height": 850}))
            print("GROUP CHECKS PASSED")
        finally:
            browser.close()
