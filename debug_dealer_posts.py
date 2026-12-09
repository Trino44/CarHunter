"""
debug_dealer_posts.py - Depuracion: lee las publicaciones de una pagina/perfil
de Facebook (por ejemplo un dealer) y las imprime. Solo lectura: no toca la BD.

Uso:
    python debug_dealer_posts.py --url "https://www.facebook.com/profile.php?id=..." --scrolls 4

Usa la sesion guardada (AUTH_STATE_FILE), igual que debug_cards.py.
"""

import argparse
import random
import re

from playwright.sync_api import sync_playwright

from config import (
    AUTH_STATE_FILE,
    HEADLESS,
    SCRAPE_TIMEOUT,
)

from scraper import check_login

SCROLL_PAUSE_SECONDS = (3, 5)
CLICK_PAUSE_SECONDS = (0.4, 0.9)
SEE_MORE_RE = re.compile(r"^\s*(Ver más|See more)\s*$", re.IGNORECASE)
POST_HREF_MARKERS = ("/posts/", "/photo", "story_fbid", "permalink")
MAX_SEE_MORE_CLICKS = 30
ARTICLE_PREVIEW_CHARS = 120
PAGE_TEXT_FILE = "dealer_page_text.txt"

DIAGNOSTIC_SELECTORS = [
    '[data-ad-preview="message"]',
    '[data-ad-comet-preview="message"]',
    '[data-ad-rendering-role="story_message"]',
    'div[aria-posinset]',
    '[role="feed"] > div',
    '[data-pagelet*="FeedUnit"]',
    '[data-pagelet*="Timeline"]',
]


def pause(page, seconds_range):
    page.wait_for_timeout(int(random.uniform(*seconds_range) * 1000))


def stop_if_blocked(page, moment):
    """True (y avisa) si Facebook redirigio a login/checkpoint."""
    if check_login(page):
        return False
    print(f"\nLOGIN/CHECKPOINT detectado {moment}. URL: {page.url}")
    print("La sesion guardada no sirve o Facebook bloqueo el acceso. Se detiene.")
    return True


def main_area(page):
    """[role="main"] si existe; si no, body."""
    main = page.locator('[role="main"]')
    return main.first if main.count() else page.locator("body")


def expand_see_more(page, label=""):
    """Clic en todo elemento visible del area principal cuyo texto sea
    exactamente 'Ver más' / 'See more' (tenga o no role="button")."""
    handles = main_area(page).get_by_text(SEE_MORE_RE).element_handles()
    found = len(handles)
    clicked = 0

    for i, handle in enumerate(handles, start=1):
        if clicked >= MAX_SEE_MORE_CLICKS:
            break
        try:
            if not handle.is_visible():
                continue
            handle.scroll_into_view_if_needed(timeout=3000)
            handle.click(timeout=3000)
            clicked += 1
        except Exception as exc:
            print(f"  (no se pudo hacer clic en 'Ver más' {i}: {type(exc).__name__})")
        pause(page, CLICK_PAUSE_SECONDS)

    print(f"'Ver más'{label}: encontrados {found}, clics {clicked} (maximo {MAX_SEE_MORE_CLICKS})")


def print_selector_diagnostics(page, samples=3, chars=200):
    print("=" * 70)
    print("DIAGNOSTICO DE SELECTORES")
    for selector in DIAGNOSTIC_SELECTORS:
        locator = page.locator(selector)
        try:
            count = locator.count()
        except Exception as exc:
            print(f"{selector}: <error: {type(exc).__name__}>")
            continue
        print(f"{selector}: {count}")
        for i in range(min(count, samples)):
            try:
                text = locator.nth(i).inner_text(timeout=5000)
            except Exception as exc:
                text = f"<error: {type(exc).__name__}>"
            print(f"  [{i + 1}] {text[:chars]!r}")


def save_page_text(page):
    """Guarda el inner_text de [role="main"] (o body) en PAGE_TEXT_FILE."""
    try:
        text = main_area(page).inner_text(timeout=10000)
    except Exception as exc:
        print(f"No se pudo leer el texto de la pagina: {exc}")
        return
    with open(PAGE_TEXT_FILE, "w", encoding="utf-8") as file:
        file.write(text)
    print(f"Texto de la pagina guardado en {PAGE_TEXT_FILE}: {len(text):,} caracteres")


def post_hrefs(article):
    """hrefs del articulo que identifican la publicacion (sin repetir)."""
    try:
        hrefs = article.evaluate(
            "el => Array.from(el.querySelectorAll('a[href]'), a => a.href)"
        )
    except Exception:
        return []

    result = []
    for href in hrefs:
        if any(marker in href for marker in POST_HREF_MARKERS) and href not in result:
            result.append(href)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--url", required=True, help="URL de la pagina o perfil de Facebook")
    parser.add_argument("--scrolls", type=int, default=4, help="numero de desplazamientos (default 4)")
    args = parser.parse_args()

    print("URL a abrir:", args.url)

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
            page.goto(args.url, wait_until="domcontentloaded", timeout=SCRAPE_TIMEOUT)
            page.wait_for_timeout(8000)
            print("URL final:", page.url)

            if stop_if_blocked(page, "al abrir la pagina"):
                return

            for i in range(max(0, args.scrolls)):
                page.mouse.wheel(0, 2500)
                print(f"Scroll {i + 1}/{args.scrolls}")
                pause(page, SCROLL_PAUSE_SECONDS)

            if stop_if_blocked(page, "despues de desplazarse"):
                return

            expand_see_more(page, " (1a pasada)")

            # Scroll extra por si cargaron mas publicaciones, y segunda expansion
            page.mouse.wheel(0, 2500)
            print("Scroll extra")
            pause(page, SCROLL_PAUSE_SECONDS)
            expand_see_more(page, " (2a pasada)")

            print_selector_diagnostics(page)
            save_page_text(page)

            articles = page.locator('[role="article"]')
            count = articles.count()

            for i in range(count):
                article = articles.nth(i)

                try:
                    text = article.inner_text(timeout=5000)
                except Exception as exc:
                    text = f"<error: {exc}>"

                print("=" * 70)
                print(f"PUBLICACION {i + 1}")
                print(f"inner_text[:{ARTICLE_PREVIEW_CHARS}]:", repr(text[:ARTICLE_PREVIEW_CHARS]))
                hrefs = post_hrefs(article)
                if hrefs:
                    for href in hrefs:
                        print("href:", href)
                else:
                    print("href: (ninguno con /posts/, /photo, story_fbid o permalink)")

            print("=" * 70)
            print("URL final:", page.url)
            print(f"Elementos [role=\"article\"] encontrados (pueden ser comentarios): {count}")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
