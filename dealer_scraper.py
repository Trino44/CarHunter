"""
dealer_scraper.py - Lee las publicaciones de una pagina de dealer en Facebook.

Usa la sesion guardada (AUTH_STATE_FILE). Facebook descarga las publicaciones
viejas al hacer scroll, por eso el texto se recolecta en CADA scroll.
No toca la base de datos (eso lo hace dealers.py).
"""

import random
import re

from playwright.sync_api import sync_playwright

from config import AUTH_STATE_FILE, HEADLESS, SCRAPE_TIMEOUT
from scraper import FacebookBlockedError, check_login

MESSAGE_SELECTOR = '[data-ad-preview="message"]'
SEE_MORE_RE = re.compile(r"^\s*(Ver más|See more)\s*$", re.IGNORECASE)
SEE_MORE_IN_TEXT_RE = re.compile(r"Ver más|See more", re.IGNORECASE)
SCROLL_PAUSE_SECONDS = (3, 5)
EXPAND_PAUSE_SECONDS = (0.5, 1.0)
DEFAULT_SCROLLS = 8


def _pause(page, seconds_range):
    page.wait_for_timeout(int(random.uniform(*seconds_range) * 1000))


def _ensure_logged_in(page, moment):
    if not check_login(page):
        print(f"\nLOGIN/CHECKPOINT detectado {moment}. URL: {page.url}")
        raise FacebookBlockedError(
            "Facebook redirigio a login/checkpoint: la sesion no sirve o hay bloqueo."
        )


def _collect_visible(page, texts, seen):
    """Lee los mensajes visibles; expande 'Ver más' DENTRO de cada uno antes de leer."""
    messages = page.locator(MESSAGE_SELECTOR)
    added = 0

    for i in range(messages.count()):
        message = messages.nth(i)
        try:
            if not message.is_visible():
                continue
            text = message.inner_text(timeout=5000)

            if SEE_MORE_IN_TEXT_RE.search(text):
                see_more = message.get_by_text(SEE_MORE_RE)
                if see_more.count():
                    message.scroll_into_view_if_needed(timeout=3000)
                    see_more.first.click(timeout=3000)
                    _pause(page, EXPAND_PAUSE_SECONDS)
                    text = message.inner_text(timeout=5000)
        except Exception as exc:
            print(f"  (no se pudo leer una publicacion: {type(exc).__name__})")
            continue

        text = text.strip()
        if text and text not in seen:
            seen.add(text)
            texts.append(text)
            added += 1

    return added


def scrape_dealer_page(page_cfg):
    """Abre la pagina del dealer y devuelve la lista de textos unicos de sus publicaciones.

    page_cfg: {"name", "url", "location", "scrolls"} (de dealer_pages.json).
    Lanza FacebookBlockedError si Facebook pide login/checkpoint.
    """
    url = page_cfg["url"]
    scrolls = int(page_cfg.get("scrolls") or DEFAULT_SCROLLS)
    texts, seen = [], set()

    print(f"\nDealer: {page_cfg.get('name') or url}")
    print("URL:", url)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context(
            storage_state=AUTH_STATE_FILE,
            viewport={"width": 1440, "height": 900},
            locale="en-US",
            timezone_id="America/Denver",
        )
        page = context.new_page()

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
            page.wait_for_timeout(8000)
            _ensure_logged_in(page, "al abrir la pagina")

            added = _collect_visible(page, texts, seen)
            print(f"Inicio: +{added} publicaciones (total {len(texts)})")

            for i in range(scrolls):
                page.mouse.wheel(0, 2500)
                _pause(page, SCROLL_PAUSE_SECONDS)
                _ensure_logged_in(page, f"en el scroll {i + 1}")
                added = _collect_visible(page, texts, seen)
                print(f"Scroll {i + 1}/{scrolls}: +{added} publicaciones (total {len(texts)})")
        finally:
            browser.close()

    return texts
