"""
One-off debug script. Dumps the outer HTML of the first few
Marketplace item links to debug_output.html so we can see
exactly where Facebook is putting the listing title.

Run this the same way you run scraper_test.py:
    python debug_cards.py
    python debug_cards.py --city sanluispotosi   # otra ciudad (slug)
    python debug_cards.py --city sanluispotosi --mode category --min 80000 --max 230000
(or add it as a service / run inside the container the same
way you run main.py, as long as AUTH_STATE_FILE is reachable)
"""

import argparse

from playwright.sync_api import sync_playwright

from config import (
    AUTH_STATE_FILE,
    HEADLESS,
    MARKETPLACE_LOCATION,
    SCRAPE_TIMEOUT,
)

from scraper import (
    MARKETPLACE_URL,
    URL_MODES,
    build_marketplace_url,
    extract_aria_metadata,
    parse_price_to_int,
)
from zones import location_in_zone

MAX_CARDS = 24
SUMMARY_SUFFIXES = ("SLP", "Chih")


def print_summary(metas):
    """Resumen: total, ubicaciones por sufijo (SLP / Chih / otras) y rango de precios."""
    counts = {suffix: 0 for suffix in SUMMARY_SUFFIXES}
    others = []
    prices = []

    for meta in metas:
        location = (meta or {}).get("location")
        for suffix in SUMMARY_SUFFIXES:
            if location_in_zone(location, [suffix]):
                counts[suffix] += 1
                break
        else:
            others.append(location or "(sin ubicacion / sin aria)")

        price = parse_price_to_int((meta or {}).get("price"))
        if price is not None:
            prices.append(price)

    print("=" * 70)
    print("RESUMEN")
    print(f"Tarjetas: {len(metas)}")
    for suffix in SUMMARY_SUFFIXES:
        print(f"Ubicaciones que terminan en {suffix!r}: {counts[suffix]}")
    print(f"Otras ubicaciones: {len(others)}")
    for location in others:
        print(f"  - {location}")
    if prices:
        print(f"Precio minimo observado: {min(prices):,}")
        print(f"Precio maximo observado: {max(prices):,}")
    else:
        print("Precio minimo/maximo: sin precios en el aria-label")


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--city", metavar="SLUG",
                        help="slug de ciudad de Marketplace (ej. elpaso); si se omite, MARKETPLACE_URL")
    parser.add_argument("--mode", choices=URL_MODES, default="search",
                        help="search (EE. UU., por defecto) o category (/marketplace/<slug>/vehicles)")
    parser.add_argument("--min", type=int, help="minPrice en la URL (solo mode category)")
    parser.add_argument("--max", type=int, help="maxPrice en la URL (solo mode category)")
    args = parser.parse_args()

    if not args.city and args.mode == "search":
        url = MARKETPLACE_URL
    else:
        url = build_marketplace_url(
            args.city or MARKETPLACE_LOCATION,
            mode=args.mode,
            min_price=args.min,
            max_price=args.max,
        )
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
        count = min(links.count(), MAX_CARDS)

        html_chunks = []
        metas = []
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

            try:
                meta = extract_aria_metadata(link)
            except Exception:
                meta = None
            metas.append(meta)

            outer = link.evaluate("el => el.outerHTML")
            html_chunks.append(f"<!-- CARD {i+1} -->\n{outer}\n")

        with open("debug_output.html", "w", encoding="utf-8") as f:
            f.write("\n\n".join(html_chunks))

        print(f"Wrote {count} cards to debug_output.html")

        print_summary(metas)

        browser.close()


if __name__ == "__main__":
    main()