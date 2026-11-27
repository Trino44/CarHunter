"""
detail_scraper.py - Abre la pagina de detalle de cada anuncio y completa sus datos.

Uso (desde main.py):
    from detail_scraper import enrich_with_details
    stats = enrich_with_details(listings, limit=40)

- Solo se llama con anuncios que YA pasaron el filtro y que aun no tienen
  detalle en la base (main.py se encarga de eso). En busquedas repetidas
  solo se visitan los anuncios nuevos.
- Pausa aleatoria entre anuncios para no navegar de forma agresiva.
- Si Facebook pide login o verificacion, se DETIENE en lugar de insistir.
- No escribe en la base de datos: solo agrega campos a cada dict.
"""

import random
import time

from playwright.sync_api import sync_playwright

from config import AUTH_STATE_FILE, HEADLESS, SCRAPE_TIMEOUT
from detail_parser import parse_detail_text


DEFAULT_LIMIT = 40
MIN_DELAY_SECONDS = 3.0
MAX_DELAY_SECONDS = 7.0

# Campos del detalle que se copian al anuncio (coinciden con columnas de la base)
DETAIL_FIELDS = (
    "mileage",
    "transmission",
    "fuel_type",
    "condition",
    "title_status",
    "description",
    "detail_text",
)

BLOCK_URL_MARKERS = ("login", "checkpoint")


# Hace clic en "Ver mas" / "See more" SOLO si esta despues del encabezado de
# la descripcion, para no tocar otros botones de la pagina.
EXPAND_DESCRIPTION_JS = """
() => {
  const headers = ["Descripción del vendedor", "Seller's description", "Seller’s description"];
  const labels = ["Ver más", "See more"];
  const nodes = Array.from(document.querySelectorAll("span, div[role='button']"));
  const header = nodes.find(n => headers.includes((n.textContent || "").trim()));
  if (!header) return false;
  const button = nodes.find(n =>
    labels.includes((n.textContent || "").trim()) &&
    (header.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING)
  );
  if (!button) return false;
  button.click();
  return true;
}
"""


def _is_blocked(page):
    url = (page.url or "").lower()
    return any(marker in url for marker in BLOCK_URL_MARKERS)


def _expand_description(page):
    try:
        clicked = page.evaluate(EXPAND_DESCRIPTION_JS)
        if clicked:
            page.wait_for_timeout(700)
        return bool(clicked)
    except Exception:
        return False


def enrich_with_details(listings, limit=DEFAULT_LIMIT,
                        min_delay=MIN_DELAY_SECONDS, max_delay=MAX_DELAY_SECONDS):
    """Visita la pagina de detalle de hasta `limit` anuncios y agrega sus datos.

    Modifica los dicts de `listings` en su lugar.
    Devuelve un dict con estadisticas: visited, with_data, errors, skipped, stopped.
    """
    stats = {
        "visited": 0,
        "with_data": 0,
        "errors": 0,
        "skipped": 0,
        "stopped": None,
    }

    if not listings or limit <= 0:
        stats["skipped"] = len(listings or [])
        return stats

    targets = listings[:limit]
    stats["skipped"] = len(listings) - len(targets)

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

            for index, listing in enumerate(targets, start=1):
                title = (
                    listing.get("title_clean")
                    or listing.get("title")
                    or listing.get("facebook_item_id")
                )
                print(f"  Detalle {index}/{len(targets)}: {title}")

                try:
                    page.goto(
                        listing["url"],
                        wait_until="domcontentloaded",
                        timeout=SCRAPE_TIMEOUT,
                    )
                    page.wait_for_timeout(2500)

                    if _is_blocked(page):
                        stats["stopped"] = (
                            "Facebook pidio login o verificacion. "
                            "Se detuvo la lectura de detalles."
                        )
                        print("  " + stats["stopped"])
                        break

                    _expand_description(page)

                    text = page.locator("body").inner_text(timeout=10000)
                    details = parse_detail_text(text)

                    for key in DETAIL_FIELDS:
                        if details.get(key) is not None:
                            listing[key] = details[key]

                    stats["visited"] += 1

                    if details.get("description") or details.get("mileage") is not None:
                        stats["with_data"] += 1

                except Exception as exc:
                    stats["errors"] += 1
                    print(f"    Error: {exc}")

                if index < len(targets):
                    time.sleep(random.uniform(min_delay, max_delay))

        finally:
            browser.close()

    return stats
