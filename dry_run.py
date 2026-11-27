"""
dry_run.py - Mide normalizer + filtros con datos reales SIN tocar PostgreSQL.

Uso:
    python dry_run.py            -> ejecuta scrape_marketplace() y guarda el
                                    resultado crudo en raw_listings.json
                                    (mismo formato que main.py)
    python dry_run.py --offline  -> NO abre navegador; lee raw_listings.json

Despues replica el flujo de main.py (normalize_listings + filtros) y explica,
anuncio por anuncio, que validacion de filters.py pasa o falla.

No importa database.py ni main.py (main.py importa database).
Escribe dry_run_report.csv (UTF-8 con BOM para Excel).
"""

import argparse
import copy
import csv
import json
import os
import re
import sys
from collections import Counter

from normalizer import normalize_listings
from filters import (
    filter_listing,
    valid_brand,
    valid_price,
    valid_vehicle,
)

RAW_FILE = "raw_listings.json"
REPORT_FILE = "dry_run_report.csv"

COLUMNS = [
    "#",
    "title",
    "year",
    "brand",
    "model",
    "price",
    "location",
    "price_ok",
    "brand_ok",
    "vehicle_ok",
    "url_ok",
    "PASA",
]

YEAR_WORD_RE = re.compile(r"\b(?:19|20)\d{2}\s+([A-Za-z][A-Za-z0-9\-]*)")


# ============================================================
# ENTRADA
# ============================================================

def save_raw_listings(listings):
    """Mismo formato que main.save_raw_listings (no se importa main por database)."""
    with open(RAW_FILE, "w", encoding="utf-8") as file:
        json.dump(listings, file, indent=4, ensure_ascii=False)


def load_raw_listings():
    if not os.path.exists(RAW_FILE):
        raise SystemExit(
            f"No existe {RAW_FILE}. Ejecuta primero: python dry_run.py"
        )

    with open(RAW_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def get_raw_listings(offline):
    if offline:
        print(f"Modo offline: leyendo {RAW_FILE} (no se abre navegador).")
        return load_raw_listings()

    # Import tardio: en modo offline no hace falta Playwright.
    from scraper import scrape_marketplace

    print("Modo online: ejecutando scrape_marketplace()...")
    raw = scrape_marketplace()
    save_raw_listings(raw)
    print(f"Crudo guardado en {RAW_FILE}.")
    return raw


# ============================================================
# EVALUACION (usa las funciones reales de filters.py)
# ============================================================

def run_check(func, listing):
    """Evalua una validacion sobre una copia; nunca altera el original."""
    try:
        return bool(func(copy.deepcopy(listing)))
    except Exception as exc:
        print(f"  Error en {func.__name__} "
              f"({listing.get('facebook_item_id')}): {exc}")
        return False


def url_check(listing):
    # filter_listing hace esta comprobacion en linea (filters.py:111-113);
    # no existe como funcion propia, asi que se replica aqui tal cual.
    url = listing.get("url")
    return bool(url and "/marketplace/item/" in url)


def evaluate(listing):
    return {
        "price_ok": run_check(valid_price, listing),
        "brand_ok": run_check(valid_brand, listing),
        "vehicle_ok": run_check(valid_vehicle, listing),
        "url_ok": url_check(listing),
        # Resultado final con la funcion real (copia, para no mutar).
        "PASA": run_check(filter_listing, listing),
    }


def build_rows(normalized):
    rows = []

    for index, listing in enumerate(normalized, start=1):
        title = (
            listing.get("title_clean")
            or listing.get("title_raw")
            or listing.get("title")
            or ""
        )

        rows.append({
            "#": index,
            "title": title,
            "year": listing.get("year"),
            "brand": listing.get("brand"),
            "model": listing.get("model"),
            "price": listing.get("price"),
            "location": listing.get("location"),
            **evaluate(listing),
        })

    return rows


# ============================================================
# SALIDA
# ============================================================

def fmt(value, width):
    text = "-" if value is None else str(value)
    text = text.replace("\n", " ")

    if len(text) > width:
        text = text[:width - 1] + "…"

    return text.ljust(width)


def yes_no(value):
    return "si" if value else "NO"


def print_table(rows):
    widths = {
        "#": 3, "title": 40, "year": 4, "brand": 10, "model": 12,
        "price": 7, "location": 18, "price_ok": 8, "brand_ok": 8,
        "vehicle_ok": 10, "url_ok": 6, "PASA": 4,
    }

    header = " | ".join(fmt(col, widths[col]) for col in COLUMNS)
    print(header)
    print("-" * len(header))

    for row in rows:
        cells = []

        for col in COLUMNS:
            value = row[col]

            if isinstance(value, bool):
                value = yes_no(value)

            cells.append(fmt(value, widths[col]))

        print(" | ".join(cells))


def unknown_brands(rows):
    counter = Counter()
    display = {}

    for row in rows:
        if row["brand"] is not None:
            continue

        match = YEAR_WORD_RE.search(row["title"] or "")

        if match:
            word = match.group(1)
            key = word.lower()
            display.setdefault(key, word)
        else:
            key = "(sin año en el título)"
            display.setdefault(key, key)

        counter[key] += 1

    return [(display[key], count) for key, count in counter.most_common()]


def print_summary(rows):
    total = len(rows)

    print()
    print("=" * 70)
    print("RESUMEN")
    print("=" * 70)
    print(f"Total de anuncios:      {total}")
    print(f"year  = None:           {sum(r['year'] is None for r in rows)}")
    print(f"brand = None:           {sum(r['brand'] is None for r in rows)}")
    print(f"model = None:           {sum(r['model'] is None for r in rows)}")
    print()

    passed = sum(r["PASA"] for r in rows)
    print(f"PASAN el filtro:        {passed}")
    print(f"NO pasan:               {total - passed}")
    print()
    print("Fallos por motivo (un anuncio puede fallar por varios):")
    print(f"  precio (valid_price):     {sum(not r['price_ok'] for r in rows)}")
    print(f"  vehiculo (valid_vehicle): {sum(not r['vehicle_ok'] for r in rows)}")
    print(f"  url:                      {sum(not r['url_ok'] for r in rows)}")
    print(f"  marca fuera de TARGET_BRANDS (valid_brand): "
          f"{sum(not r['brand_ok'] for r in rows)}")
    print("  (valid_brand por si sola no rechaza: filter_listing solo la usa"
          " dentro de valid_vehicle)")

    print()
    print("Marcas no reconocidas (brand None, palabra tras el año):")

    unknown = unknown_brands(rows)

    if not unknown:
        print("  (ninguna)")

    for word, count in unknown:
        print(f"  {count:>4}  {word}")


def write_csv(rows):
    with open(REPORT_FILE, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()

        for row in rows:
            writer.writerow({
                col: ("" if row[col] is None else row[col])
                for col in COLUMNS
            })

    print(f"\nReporte escrito en {REPORT_FILE}")


# ============================================================
# MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Dry run de normalizer + filtros (sin base de datos)."
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help=f"No abre navegador; lee {RAW_FILE}.",
    )
    args = parser.parse_args()

    # Evita UnicodeEncodeError en consolas de Windows con emojis en titulos.
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    print("=" * 70)
    print("CARHUNTER - DRY RUN (no escribe en PostgreSQL)")
    print("=" * 70)

    raw_listings = get_raw_listings(args.offline)
    print("Raw listings:", len(raw_listings))

    normalized = normalize_listings(raw_listings)
    print("Normalized:", len(normalized))
    print()

    rows = build_rows(normalized)

    print_table(rows)
    print_summary(rows)
    write_csv(rows)


if __name__ == "__main__":
    main()
