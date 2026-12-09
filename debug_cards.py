"""
One-off debug script. Dumps the outer HTML of the first few
Marketplace item links to debug_output.html so we can see
exactly where Facebook is putting the listing title.

Run this the same way you run scraper_test.py:
    python debug_cards.py
    python debug_cards.py --city sanluispotosi   # otra ciudad (slug)
(or add it as a service / run inside the container the same
way you run main.py, as long as AUTH_STATE_FILE is reachable)
"""

import argparse

from playwright.sync_api import sync_playwright

from config import (
    AUTH_STATE_FILE,
    HEADLESS,
    SCRAPE_TIMEOUT,
)

from scraper import MARKETPLACE_URL, build_marketplace_url


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--city", metavar="SLUG",
                        help="slug de ciudad de Marketplace (ej. elpaso); si se omite, MARKETPLACE_URL")
    args = parser.parse_args()
    url = build_marketplace_url(args.city) if args.city else MARKETPLACE_URL
    print("URL a abrir:", url)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            storage_state=AUTH_STATE_FILE,
            viewport={"width": 1440, "height": 900},
            locale="en-US",
            timezone_id="America/Denver",
        )
        page = context.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
        page.wait_for_timeout(8000)
        print("URL final:", page.url)

        page.wait_for_selector('a[href*="/marketplace/item/"]', timeout=30000)

        links = page.locator('a[href*="/marketplace/item/"]')
        count = min(links.count(), 8)

        html_chunks = []
        for i in range(count):
            link = links.nth(i)

            try:
                aria = link.get_attribute("aria-label")
            except Exception as exc:
                aria = f"<error: {exc}>"

            try:
                text = link.inner_text(timeout=5000)
            except Exception as exc:
                text = f"<error: {exc}>"

            print("=" * 70)
            print(f"CARD {i+1}")
            print("aria-label:", repr(aria))
            print("inner_text:", repr(text))

            outer = link.evaluate("el => el.outerHTML")
            html_chunks.append(f"<!-- CARD {i+1} -->\n{outer}\n")

        with open("debug_output.html", "w", encoding="utf-8") as f:
            f.write("\n\n".join(html_chunks))

        print(f"Wrote {count} cards to debug_output.html")

        browser.close()


if __name__ == "__main__":
    main()