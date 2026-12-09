"""
dealers.py - Extrae ofertas de DEALERS (paginas de Facebook) y las guarda en
la tabla dealer_offers.

Uso:
    python dealers.py

Recorre dealer_pages.json, lee las publicaciones, las parsea (dealer_parser)
y las guarda. Pausa de 20-40 s entre paginas. Si Facebook pide login o
checkpoint, se detienen las paginas restantes.
"""

import json
import random
import time

from database import create_tables, save_dealer_offers
from dealer_parser import parse_dealer_post
from dealer_scraper import scrape_dealer_page
from scraper import FacebookBlockedError

DEALER_PAGES_FILE = "dealer_pages.json"
PAGE_PAUSE_SECONDS = (20, 40)


def load_dealer_pages(path=DEALER_PAGES_FILE):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def build_offers(texts, page_cfg):
    """Parsea los textos de una pagina. Una oferta por stock_number:
    si hay version completa y truncada de la misma, gana la completa.

    Devuelve (ofertas, carros_parseados, sin_stock).
    """
    by_stock = {}
    cars = 0
    without_stock = 0

    for text in texts:
        parsed = parse_dealer_post(text)
        if parsed is None:
            continue
        cars += 1
        if not parsed["stock_number"]:
            without_stock += 1
            continue

        offer = dict(
            parsed,
            dealer_name=page_cfg.get("name"),
            dealer_url=page_cfg["url"],
            location=page_cfg.get("location"),
        )
        current = by_stock.get(offer["stock_number"])
        if current is None or (current["truncated"] and not offer["truncated"]):
            by_stock[offer["stock_number"]] = offer

    return list(by_stock.values()), cars, without_stock


def main():
    pages = load_dealer_pages()
    create_tables()

    totals = {"posts": 0, "cars": 0, "offers": 0, "vu": 0, "truncated": 0,
              "without_stock": 0, "saved": 0}

    for index, page_cfg in enumerate(pages, start=1):
        try:
            texts = scrape_dealer_page(page_cfg)
        except FacebookBlockedError as exc:
            print(f"\nAVISO: {exc}")
            print("Se detienen las paginas restantes.")
            break
        except Exception as exc:
            print(f"\nError en {page_cfg.get('name')}: {exc}. Se continua con la siguiente.")
            texts = []

        offers, cars, without_stock = build_offers(texts, page_cfg)
        saved = save_dealer_offers(offers)

        with_vu = sum(1 for o in offers if o["vu_nacional_mxn"] is not None)
        truncated = sum(1 for o in offers if o["truncated"])
        print(f"{page_cfg.get('name')}: {len(texts)} publicaciones leidas, {cars} carros, "
              f"{len(offers)} ofertas unicas, {with_vu} con VU, {truncated} truncadas, "
              f"{without_stock} sin stock (no se guardan), {saved} guardadas")

        totals["posts"] += len(texts)
        totals["cars"] += cars
        totals["offers"] += len(offers)
        totals["vu"] += with_vu
        totals["truncated"] += truncated
        totals["without_stock"] += without_stock
        totals["saved"] += saved

        if index < len(pages):
            pause = random.uniform(*PAGE_PAUSE_SECONDS)
            print(f"Pausa de {pause:.0f} s antes de la siguiente pagina...")
            time.sleep(pause)

    print("\nRESUMEN DEALERS")
    print(f"Publicaciones leidas: {totals['posts']}")
    print(f"Carros: {totals['cars']} ({totals['offers']} ofertas unicas, "
          f"{totals['without_stock']} sin numero de stock)")
    print(f"Con VU: {totals['vu']}")
    print(f"Truncadas: {totals['truncated']}")
    print(f"Guardadas en dealer_offers: {totals['saved']}")


if __name__ == "__main__":
    main()
