"""
main.py - Busqueda completa de CarHunter.

Uso:
    python main.py                 -> rango de precio de config/.env
    python main.py --max 5000      -> cambia el precio maximo solo esta vez
    python main.py --min 2000 --max 6000
    python main.py --no-open       -> genera el reporte sin abrir el navegador
    python main.py --no-details    -> no abre la pagina de detalle (mas rapido)
    python main.py --details-limit 10  -> maximo de paginas de detalle por busqueda

Flujo:
    scraping -> raw_listings.json -> normalizar -> filtrar
    -> pagina de detalle (solo anuncios que aun no la tienen) -> PostgreSQL
    -> reporte HTML en reports/ (se abre en el navegador)
"""

import argparse
import json

from config import MARKETPLACE_LOCATION, MIN_PRICE, MAX_PRICE
from scraper import scrape_marketplace
from normalizer import normalize_listings
from filters import filter_listings
from database import (
    create_tables,
    save_listings,
    start_run,
    finish_run,
    fetch_run_listings,
    fetch_ids_with_details,
)
from detail_scraper import DEFAULT_LIMIT, enrich_with_details
from report import write_report, summarize, prepare_listing

RAW_FILE = "raw_listings.json"


def save_raw_listings(listings):
    with open(RAW_FILE, "w", encoding="utf-8") as file:
        json.dump(listings, file, indent=4, ensure_ascii=False)


def parse_args():
    parser = argparse.ArgumentParser(
        description="CarHunter: busca autos en Facebook Marketplace y genera un reporte."
    )
    parser.add_argument("--min", type=int, default=None,
                        help=f"Precio minimo en USD (default: {MIN_PRICE}).")
    parser.add_argument("--max", type=int, default=None,
                        help=f"Precio maximo en USD (default: {MAX_PRICE}).")
    parser.add_argument("--no-open", action="store_true",
                        help="No abrir el reporte en el navegador.")
    parser.add_argument("--no-details", action="store_true",
                        help="No abrir la pagina de detalle de los anuncios.")
    parser.add_argument("--details-limit", type=int, default=DEFAULT_LIMIT,
                        help=f"Maximo de paginas de detalle por busqueda (default: {DEFAULT_LIMIT}).")
    return parser.parse_args()


def main():
    args = parse_args()

    min_price = args.min if args.min is not None else MIN_PRICE
    max_price = args.max if args.max is not None else MAX_PRICE

    if min_price > max_price:
        raise SystemExit(
            f"Rango invalido: --min {min_price} es mayor que --max {max_price}."
        )

    print()
    print("=" * 70)
    print("CARHUNTER")
    print(f"Rango de precio: ${min_price:,} - ${max_price:,}")
    print("=" * 70)

    print("\nPreparing database...")
    create_tables()
    run_id, run_started_at = start_run(min_price, max_price)

    print("\nStarting Facebook Marketplace scraper...")
    raw_listings = scrape_marketplace()
    print("\nRaw listings:", len(raw_listings))
    save_raw_listings(raw_listings)

    print("\nNormalizing listings...")
    normalized = normalize_listings(raw_listings)
    print("Normalized:", len(normalized))

    print("\nApplying vehicle / price filters...")
    filtered = filter_listings(normalized, min_price=min_price, max_price=max_price)
    print("Accepted:", len(filtered))

    detail_stats = None

    if args.no_details:
        print("\nDetail pages: skipped (--no-details).")
    else:
        already = fetch_ids_with_details(
            [listing.get("facebook_item_id") for listing in filtered]
        )
        pending = [
            listing for listing in filtered
            if listing.get("facebook_item_id") not in already
        ]
        print(
            f"\nDetail pages: {len(pending)} pending, "
            f"{len(filtered) - len(pending)} already in database."
        )
        if pending:
            detail_stats = enrich_with_details(pending, limit=args.details_limit)

    print("\nSaving listings to PostgreSQL...")
    saved = save_listings(filtered)

    finish_run(run_id, len(raw_listings), len(filtered), saved)

    print("\nGenerating HTML report...")
    rows = fetch_run_listings(run_started_at)
    report_path = write_report(
        rows,
        run_started_at=run_started_at,
        min_price=min_price,
        max_price=max_price,
        location=MARKETPLACE_LOCATION,
        open_browser=not args.no_open,
    )

    summary = summarize([prepare_listing(row, run_started_at) for row in rows])

    print()
    print("=" * 70)
    print("FINAL RESULTS")
    print("=" * 70)
    print("Raw Marketplace listings:", len(raw_listings))
    print("Target listings:", len(filtered))
    print("Database saves:", saved)
    if detail_stats:
        print(
            f"Detail pages: {detail_stats['visited']} visited, "
            f"{detail_stats['with_data']} with data, "
            f"{detail_stats['errors']} errors, "
            f"{detail_stats['skipped']} left for next search"
        )
        if detail_stats["stopped"]:
            print("WARNING:", detail_stats["stopped"])
    print("New since last search:", summary["new"])
    print("With alerts:", summary["with_alerts"])
    print("Report:", report_path)
    print("=" * 70)


if __name__ == "__main__":
    main()
