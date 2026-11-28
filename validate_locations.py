"""
validate_locations.py - Comprueba que los slugs de locations.json existen
en Facebook Marketplace. NO toca la base de datos.

Uso:
    python validate_locations.py --state TX

Para cada ciudad del estado abre la URL de busqueda con la sesion guardada
(auth_state.json) y reporta:
    - URL final
    - si la URL final sigue conteniendo el slug
    - cuantos enlaces /marketplace/item/ hay
    - OK / FALLO

Pausa aleatoria de 8 a 15 s entre ciudades. Se detiene si Facebook pide login.
"""

import argparse
import json
import os
import random
import sys
import time

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from config import AUTH_STATE_FILE, HEADLESS, SCRAPE_TIMEOUT
from scraper import build_marketplace_url, check_login


LOCATIONS_FILE = "locations.json"
PAUSE_SECONDS = (8, 15)
ITEM_SELECTOR = 'a[href*="/marketplace/item/"]'


def load_cities(state):
    with open(LOCATIONS_FILE, "r", encoding="utf-8") as file:
        catalog = json.load(file)

    code = state.strip().upper()

    if code not in catalog:
        raise SystemExit(
            f"Estado '{code}' no esta en {LOCATIONS_FILE}. "
            f"Disponibles: {', '.join(sorted(catalog))}"
        )

    return code, catalog[code].get("cities", [])


def check_city(page, slug):
    url = build_marketplace_url(slug)

    page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
    page.wait_for_timeout(5000)

    if not check_login(page):
        return {"slug": slug, "final_url": page.url, "blocked": True,
                "slug_in_url": False, "items": 0, "ok": False}

    try:
        page.locator(ITEM_SELECTOR).first.wait_for(state="attached", timeout=15000)
    except PlaywrightTimeoutError:
        pass

    final_url = page.url
    slug_in_url = f"/marketplace/{slug.lower()}" in final_url.lower()
    items = page.locator(ITEM_SELECTOR).count()

    return {
        "slug": slug,
        "final_url": final_url,
        "blocked": False,
        "slug_in_url": slug_in_url,
        "items": items,
        "ok": slug_in_url and items > 0,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Valida los slugs de ciudades de locations.json (no toca la base)."
    )
    parser.add_argument("--state", required=True, metavar="XX",
                        help="Estado a validar, ej. TX.")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    if not os.path.exists(AUTH_STATE_FILE):
        raise SystemExit(
            f"No existe {AUTH_STATE_FILE}. Ejecuta primero: python create_session.py"
        )

    code, cities = load_cities(args.state)

    if not cities:
        raise SystemExit(f"El estado {code} no tiene ciudades en {LOCATIONS_FILE}.")

    print("=" * 70)
    print(f"CARHUNTER - VALIDAR UBICACIONES ({code}, {len(cities)} ciudades)")
    print("No se guarda nada en la base de datos.")
    print("=" * 70)

    results = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=HEADLESS)

        try:
            context = browser.new_context(
                storage_state=AUTH_STATE_FILE,
                viewport={"width": 1440, "height": 900},
                locale="en-US",
                timezone_id="America/Denver",
            )
            page = context.new_page()

            for index, slug in enumerate(cities, start=1):
                print(f"\n[{index}/{len(cities)}] {slug}")

                try:
                    result = check_city(page, slug)
                except Exception as exc:
                    result = {"slug": slug, "final_url": f"<error: {exc}>",
                              "blocked": False, "slug_in_url": False,
                              "items": 0, "ok": False}

                results.append(result)

                print(f"  URL final:      {result['final_url']}")
                print(f"  Slug en la URL: {'si' if result['slug_in_url'] else 'NO'}")
                print(f"  Anuncios:       {result['items']}")
                print(f"  Resultado:      {'OK' if result['ok'] else 'FALLO'}")

                if result["blocked"]:
                    print("\nFacebook pidio login o verificacion. Se detiene la validacion.")
                    print("Renueva la sesion con: python create_session.py")
                    break

                if index < len(cities):
                    time.sleep(random.uniform(*PAUSE_SECONDS))
        finally:
            browser.close()

    print()
    print("=" * 70)
    print("RESUMEN")
    print("=" * 70)

    for result in results:
        status = "OK" if result["ok"] else ("BLOQUEO" if result["blocked"] else "FALLO")
        print(f"  {status:<7} {result['slug']:<16} anuncios={result['items']:<4} "
              f"slug_en_url={'si' if result['slug_in_url'] else 'no'}")

    checked = {result["slug"] for result in results}
    pending = [slug for slug in cities if slug not in checked]

    if pending:
        print(f"  Sin revisar: {', '.join(pending)}")

    ok_count = sum(result["ok"] for result in results)
    print(f"\n{ok_count}/{len(results)} OK")


if __name__ == "__main__":
    main()
