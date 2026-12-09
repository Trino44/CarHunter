"""
track.py - Seguimiento de anuncios: revisa si los anuncios que ya no salieron
en la ultima busqueda siguen activos, se vendieron o se retiraron.

Uso:
    python track.py                        -> San Luis Potosi, hasta 25 anuncios
    python track.py --city ciudadjuarez --limit 10
    python track.py --debug                -> imprime URL final, estado, motivo y snippet

Los 'unknown' se anexan a track_unknown.txt para calibrar el clasificador.
"""

import argparse
from collections import Counter

from database import create_tables, fetch_listings_to_check, update_listing_status
from status_checker import UNKNOWN_FILE, check_listings

STATUS_ORDER = ("active", "pending", "sold", "unavailable", "unknown")


def parse_args():
    parser = argparse.ArgumentParser(description="Revisa el estado de anuncios (velocidad de venta).")
    parser.add_argument("--city", default="sanluispotosi", metavar="SLUG",
                        help="search_location a revisar (default sanluispotosi)")
    parser.add_argument("--limit", type=int, default=25, help="maximo de anuncios (default 25)")
    parser.add_argument("--debug", action="store_true", help="imprime detalle de cada anuncio")
    return parser.parse_args()


def main():
    args = parse_args()
    create_tables()

    listings = fetch_listings_to_check(args.city, args.limit)
    print(f"Anuncios por revisar en {args.city}: {len(listings)} (limite {args.limit})")
    if not listings:
        return

    results, stopped = check_listings(listings, debug=args.debug)

    saved = 0
    for result in results:
        if update_listing_status(result["facebook_item_id"], result["status"], result["snippet"]):
            saved += 1

    counts = Counter(result["status"] for result in results)
    print("\nRESUMEN")
    print(f"Revisados: {len(results)} de {len(listings)} · guardados: {saved}")
    for status in STATUS_ORDER:
        print(f"  {status}: {counts.get(status, 0)}")
    if counts.get("unknown"):
        print(f"Los 'unknown' se anexaron a {UNKNOWN_FILE} para calibrar.")
    if stopped:
        print(f"AVISO: {stopped}")


if __name__ == "__main__":
    main()
