"""
status_checker.py - Revisa si un anuncio de Marketplace sigue activo, esta
pendiente, se vendio o ya no esta disponible (velocidad de venta, fase 3b).

classify_status() es una funcion PURA (se prueba sin navegador).
check_listings() abre cada anuncio con la sesion guardada (AUTH_STATE_FILE).
"""

import random
import re
from datetime import datetime

from playwright.sync_api import sync_playwright

from config import AUTH_STATE_FILE, HEADLESS, SCRAPE_TIMEOUT
from detail_parser import (
    DESCRIPTION_HEADERS,
    INFO_HEADERS,
    LISTING_END,
    _index_of,
    fold,
    split_lines,
)

UNKNOWN_FILE = "track_unknown.txt"
SNIPPET_CHARS = 600
HEAD_LINES = 15
DELAY_SECONDS = (4, 8)
BLOCK_URL_MARKERS = ("login", "checkpoint")

# Fin del menu lateral de Marketplace: el anuncio empieza en la linea siguiente
NAV_END = {
    "grupos de compraventa",
    "buy and sell groups",
}

UNAVAILABLE_PHRASES = (
    "ya no esta disponible",
    "no longer available",
    "este contenido no esta disponible",
    "this content isnt available",
    "this content isn't available",
    "publicacion no disponible",
)

SOLD_RE = re.compile(r"\b(?:vendido|vendida|sold)\b")
PENDING_RE = re.compile(r"\b(?:pendiente|pending)\b")
PRICE_RE = re.compile(r"(?:\$\s?\d|\bgratis\b|\bfree\b)")
MESSAGE_LINES = ("enviar mensaje", "message", "send seller a message")


def listing_lines(text):
    """(lineas de la parte del anuncio, indice de 'Informacion sobre este vehiculo').

    Empieza despues del menu lateral ("Grupos de compraventa") y termina antes de
    los datos del vendedor / "Sugerencias de hoy" (mismos marcadores que
    detail_parser.LISTING_END).
    """
    lines = [line for line in split_lines(text) if line]
    folded = [fold(line) for line in lines]

    nav_end = _index_of(folded, NAV_END)
    start = nav_end + 1 if nav_end is not None else 0

    info = _index_of(folded, INFO_HEADERS, start)
    desc = _index_of(folded, DESCRIPTION_HEADERS, start)
    search_from = max(i for i in (info, desc, start) if i is not None)
    end = _index_of(folded, LISTING_END, search_from)
    if end is None:
        end = len(lines)

    part = lines[start:end]
    info_in_part = (info - start) if info is not None and info < end else None
    return part, info_in_part


def _head(part, info_index):
    """Primeras HEAD_LINES lineas del anuncio (titulo, precio...), antes de la ficha."""
    stop = min(HEAD_LINES, len(part))
    if info_index is not None:
        stop = min(stop, info_index)
    return part[:stop]


def classify_status(text, final_url):
    """Devuelve (status, motivo).

    status: 'unavailable' | 'sold' | 'pending' | 'active' | 'unknown'
    """
    url = (final_url or "").lower()
    if "/marketplace/item/" not in url:
        return "unavailable", f"la URL final ya no es de un anuncio: {final_url}"

    whole = fold(text)
    for phrase in UNAVAILABLE_PHRASES:
        if fold(phrase) in whole:
            return "unavailable", f'el texto dice "{phrase}"'

    part, info_index = listing_lines(text)
    head = [fold(line) for line in _head(part, info_index)]
    head_text = "\n".join(head)

    match = SOLD_RE.search(head_text)
    if match:
        return "sold", f'"{match.group(0)}" cerca del titulo/precio'

    match = PENDING_RE.search(head_text)
    if match:
        return "pending", f'"{match.group(0)}" cerca del titulo/precio'

    has_price = bool(PRICE_RE.search(head_text))
    folded_part = [fold(line) for line in part]
    has_message = any(line in MESSAGE_LINES for line in folded_part)
    if has_price and has_message:
        return "active", "tiene precio y boton de mensaje"

    return "unknown", f"precio={'si' if has_price else 'no'}, mensaje={'si' if has_message else 'no'}"


def listing_snippet(text, limit=SNIPPET_CHARS):
    """Primeros caracteres de la parte del anuncio (sin menu ni datos del vendedor)."""
    part, _ = listing_lines(text)
    return "\n".join(part)[:limit]


def _append_unknown(listing, final_url, reason, snippet):
    with open(UNKNOWN_FILE, "a", encoding="utf-8") as file:
        file.write("=" * 70 + "\n")
        file.write(f"{datetime.now():%Y-%m-%d %H:%M}  id={listing.get('facebook_item_id')}\n")
        file.write(f"URL: {listing.get('url')}\n")
        file.write(f"URL final: {final_url}\n")
        file.write(f"Motivo: {reason}\n")
        file.write(snippet + "\n")


def check_listings(listings, debug=False):
    """Abre cada anuncio y clasifica su estado.

    Devuelve (resultados, motivo_de_paro). Cada resultado:
    {facebook_item_id, status, reason, snippet, final_url}.
    Si Facebook pide login/checkpoint se detiene y motivo_de_paro lo explica.
    Los anuncios con error de carga no se incluyen en los resultados.
    """
    results = []
    stopped = None
    if not listings:
        return results, stopped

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

            for index, listing in enumerate(listings, start=1):
                print(f"  Revisando {index}/{len(listings)}: {listing.get('title') or listing.get('facebook_item_id')}")
                try:
                    page.goto(listing["url"], wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
                    page.wait_for_timeout(3000)
                    final_url = page.url or ""

                    if any(marker in final_url.lower() for marker in BLOCK_URL_MARKERS):
                        stopped = "Facebook pidio login o verificacion. Se detuvo la revision."
                        print("  " + stopped)
                        break

                    text = page.locator("body").inner_text(timeout=10000)
                except Exception as exc:
                    print(f"    Error: {type(exc).__name__}: {exc}")
                    text = None

                if text is not None:
                    status, reason = classify_status(text, final_url)
                    snippet = listing_snippet(text)
                    results.append({
                        "facebook_item_id": listing.get("facebook_item_id"),
                        "status": status,
                        "reason": reason,
                        "snippet": snippet,
                        "final_url": final_url,
                    })
                    if debug:
                        print(f"    URL final: {final_url}")
                        print(f"    Estado: {status} ({reason})")
                        print(f"    Snippet: {snippet!r}")
                    if status == "unknown":
                        _append_unknown(listing, final_url, reason, snippet)

                if index < len(listings):
                    page.wait_for_timeout(int(random.uniform(*DELAY_SECONDS) * 1000))
        finally:
            browser.close()

    return results, stopped
