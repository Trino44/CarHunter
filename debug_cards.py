"""
One-off debug script. Dumps the outer HTML of the first few
Marketplace item links to debug_output.html so we can see
exactly where Facebook is putting the listing title.

Run this the same way you run scraper_test.py:
    python debug_cards.py
(or add it as a service / run inside the container the same
way you run main.py, as long as AUTH_STATE_FILE is reachable)
"""

from playwright.sync_api import sync_playwright

from config import (
    BEIRUT_LOCATION_ID,
    VEHICLE_CATEGORY_ID,
    FACEBOOK_BASE_URL,
    AUTH_STATE_FILE,
    HEADLESS,
    SCRAPE_TIMEOUT,
)

MARKETPLACE_URL = (
    f"{FACEBOOK_BASE_URL}/marketplace/{BEIRUT_LOCATION_ID}"
    f"/search?query=Vehicles&category_id={VEHICLE_CATEGORY_ID}&exact=false"
)


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            storage_state=AUTH_STATE_FILE,
            viewport={"width": 1440, "height": 900},
            locale="en-US",
            timezone_id="Asia/Beirut",
        )
        page = context.new_page()
        page.goto(MARKETPLACE_URL, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
        page.wait_for_timeout(8000)

        page.wait_for_selector('a[href*="/marketplace/item/"]', timeout=30000)

        links = page.locator('a[href*="/marketplace/item/"]')
        count = min(links.count(), 5)

        html_chunks = []
        for i in range(count):
            outer = links.nth(i).evaluate("el => el.outerHTML")
            html_chunks.append(f"<!-- CARD {i+1} -->\n{outer}\n")

        with open("debug_output.html", "w", encoding="utf-8") as f:
            f.write("\n\n".join(html_chunks))

        print(f"Wrote {count} cards to debug_output.html")

        browser.close()


if __name__ == "__main__":
    main()