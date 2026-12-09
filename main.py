"""
main.py - Busqueda completa de CarHunter.

Uso:
    python main.py                 -> rango de precio de config/.env
    python main.py --max 5000      -> cambia el precio maximo solo esta vez
    python main.py --min 2000 --max 6000
    python main.py --no-open       -> genera el reporte sin abrir el navegador
    python main.py --no-details    -> no abre la pagina de detalle (mas rapido)
    python main.py --details-limit 10  -> maximo de paginas de detalle por busqueda

Ubicacion (elige una; por defecto MARKETPLACE_LOCATION de config/.env):
    python main.py --city lascruces    -> una ciudad
    python main.py --state TX          -> todas las ciudades de TX en locations.json
    python main.py --all               -> todo el catalogo (pide confirmacion)
    python main.py --state TX --max-cities 3   -> tope de ciudades (default 8)
    python main.py --state MX          -> Mexico: precios en MXN y rango del estado

Moneda: la del estado en locations.json ("currency"; default USD). No se
pueden mezclar USD y MXN en una misma busqueda. Sin --min/--max se usa el
min_price/max_price del estado si existe; si no, el de config/.env.

Flujo:
    scraping (una o varias ciudades) -> raw_listings.json -> normalizar -> filtrar
    -> pagina de detalle (solo anuncios que aun no la tienen) -> PostgreSQL
    -> reporte HTML en reports/ (se abre en el navegador)
"""

import argparse
import json
import random
import re
import time
import unicodedata

from config import MARKETPLACE_LOCATION, MIN_PRICE, MAX_PRICE
from scraper import scrape_marketplace, FacebookBlockedError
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
LOCATIONS_FILE = "locations.json"

DEFAULT_MAX_CITIES = 8
CITY_PAUSE_SECONDS = (20, 45)

# Estimacion de tiempo para --all
MINUTES_PER_CITY = 1.5
SECONDS_PER_DETAIL = 10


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

    where = parser.add_mutually_exclusive_group()
    where.add_argument("--city", metavar="SLUG",
                       help=f"Una ciudad (slug de Marketplace). Default: {MARKETPLACE_LOCATION}.")
    where.add_argument("--state", metavar="XX",
                       help=f"Todas las ciudades de ese estado en {LOCATIONS_FILE}.")
    where.add_argument("--all", action="store_true",
                       help=f"Todo el catalogo de {LOCATIONS_FILE} (pide confirmacion).")

    parser.add_argument("--max-cities", type=int, default=DEFAULT_MAX_CITIES,
                        help=f"Tope de ciudades por ejecucion (default: {DEFAULT_MAX_CITIES}).")
    return parser.parse_args()


# ============================================================
# UBICACIONES
# ============================================================

def load_locations(required=True):
    try:
        with open(LOCATIONS_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        if not required:
            return {}
        raise SystemExit(f"No existe {LOCATIONS_FILE}.")
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{LOCATIONS_FILE} no es JSON valido: {exc}")


def state_of_city(city, catalog):
    """Codigo del estado (ej. "MX") que contiene la ciudad, o None."""
    for code, state in catalog.items():
        if city in state.get("cities", []):
            return code
    return None


def location_settings(cities, catalog):
    """Moneda y rango de precio segun los estados de las ciudades.

    - Moneda: la del estado ("currency"); si no la tiene, "USD".
    - Si las ciudades tienen monedas distintas, se detiene.
    - Rango: min_price/max_price del estado si todas las ciudades comparten
      el mismo rango; si no, None (main usa el de config).
    """
    currencies = {}
    ranges = set()

    for city in cities:
        state = catalog.get(state_of_city(city, catalog)) or {}
        currency = str(state.get("currency") or "USD").upper()
        currencies.setdefault(currency, []).append(city)

        if state.get("min_price") is not None or state.get("max_price") is not None:
            ranges.add((state.get("min_price"), state.get("max_price")))
        else:
            ranges.add((None, None))

    if len(currencies) > 1:
        detail = "; ".join(
            f"{currency}: {', '.join(names)}" for currency, names in currencies.items()
        )
        raise SystemExit(
            "No se pueden mezclar USD y MXN en una búsqueda. "
            f"({detail}). Busca cada moneda por separado."
        )

    min_price, max_price = ranges.pop() if len(ranges) == 1 else (None, None)

    return {
        "currency": next(iter(currencies)),
        "min_price": min_price,
        "max_price": max_price,
    }


def unique(items):
    seen = set()
    result = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def estimate_minutes(city_count, args):
    pauses = max(city_count - 1, 0) * sum(CITY_PAUSE_SECONDS) / 2
    details = 0 if args.no_details else max(args.details_limit, 0) * SECONDS_PER_DETAIL
    return city_count * MINUTES_PER_CITY + (pauses + details) / 60


def confirm(question):
    try:
        answer = input(f"{question} (s/n): ")
    except EOFError:
        return False
    return answer.strip().lower() in ("s", "si", "sí", "y", "yes")


def resolve_cities(args):
    """Devuelve (slugs a buscar, ajustes de moneda/rango) segun --city / --state / --all."""
    if args.max_cities < 1:
        raise SystemExit("--max-cities debe ser 1 o mayor.")

    if args.city:
        cities = [args.city.strip().lower()]

    elif args.state:
        catalog = load_locations()
        code = args.state.strip().upper()
        if code not in catalog:
            raise SystemExit(
                f"Estado '{code}' no esta en {LOCATIONS_FILE}. "
                f"Disponibles: {', '.join(sorted(catalog))}"
            )
        cities = unique(catalog[code].get("cities", []))
        print(f"Estado {code} ({catalog[code].get('name', code)}): {len(cities)} ciudades.")

    elif args.all:
        catalog = load_locations()
        cities = unique(
            city
            for state in catalog.values()
            for city in state.get("cities", [])
        )

    else:
        cities = [MARKETPLACE_LOCATION]

    if not cities:
        raise SystemExit("No hay ciudades para buscar.")

    total = len(cities)

    if total > args.max_cities:
        print(
            f"Tope --max-cities {args.max_cities}: se buscaran {args.max_cities} "
            f"de {total} ciudades. Omitidas: {', '.join(cities[args.max_cities:])}"
        )
        cities = cities[:args.max_cities]

    # Moneda y rango segun el estado de cada ciudad (antes de pedir confirmacion)
    settings = location_settings(cities, load_locations(required=False))

    if args.all:
        minutes = estimate_minutes(len(cities), args)
        print(
            f"\nCatalogo completo: {total} ciudades; esta ejecucion buscara "
            f"{len(cities)}.\nTiempo estimado: ~{minutes:.0f} min "
            f"(~{MINUTES_PER_CITY} min por ciudad + pausas entre ciudades"
            + ("" if args.no_details else " + paginas de detalle")
            + ")."
        )
        if not confirm("Continuar?"):
            raise SystemExit("Cancelado.")

    return cities, settings


# ============================================================
# FILTRO POR ZONA (Facebook mezcla anuncios de otras ciudades)
# ============================================================

def allowed_locations_map(catalog):
    """Junta los "allowed_locations" de todos los estados: {slug: [sufijos]}."""
    allowed = {}
    for state in catalog.values():
        for city, suffixes in (state.get("allowed_locations") or {}).items():
            allowed[city] = list(suffixes or [])
    return allowed


def _fold_location(text):
    """Minusculas, sin acentos, espacios colapsados, sin puntos/espacios al final."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = " ".join(text.lower().split())
    return text.rstrip(". ")


def location_in_zone(location, suffixes):
    """True si la ubicacion termina en alguno de los sufijos (palabra completa).

    "Juárez, Chih." con ["Chih"] -> True; "Irapuato, Gto" con ["SLP"] -> False.
    """
    folded = _fold_location(location)
    if not folded:
        return False

    for suffix in suffixes:
        target = _fold_location(suffix)
        if target and re.search(r"(?:^|[^a-z0-9])" + re.escape(target) + r"$", folded):
            return True

    return False


def filter_by_zone(listings, allowed_map):
    """Funcion pura: descarta anuncios fuera de la zona de su ciudad de busqueda.

    - Solo se filtran las ciudades con lista en allowed_map; las demas pasan.
    - Para esas ciudades, un anuncio sin location tambien se descarta.
    Devuelve (conservados, descartados_por_ciudad) donde
    descartados_por_ciudad = {slug: [location, ...]}.
    """
    kept = []
    discarded = {}

    for listing in listings:
        city = listing.get("search_location")
        suffixes = allowed_map.get(city)

        if not suffixes or location_in_zone(listing.get("location"), suffixes):
            kept.append(listing)
        else:
            discarded.setdefault(city, []).append(listing.get("location"))

    return kept, discarded


def print_zone_report(discarded, examples=5):
    if not discarded:
        print("Fuera de zona: 0")
        return

    for city, locations in discarded.items():
        samples = []
        for location in locations:
            label = location or "(sin ubicacion)"
            if label not in samples:
                samples.append(label)
            if len(samples) == examples:
                break
        print(f"Fuera de zona en {city}: {len(locations)} descartados. "
              f"Ejemplos: {'; '.join(samples)}")


def scrape_cities(cities):
    """Busca cada ciudad. Si Facebook bloquea, detiene las restantes.

    Devuelve (listings_sin_duplicados, resumen_por_ciudad, ciudades_buscadas).
    """
    all_listings = []
    seen_ids = set()
    per_city = {city: {"raw": 0, "unique": 0, "status": "no buscada"} for city in cities}
    searched = []

    for index, city in enumerate(cities, start=1):
        print(f"\n--- Ciudad {index}/{len(cities)}: {city} ---")

        try:
            city_listings = scrape_marketplace(city)
        except FacebookBlockedError as exc:
            per_city[city]["status"] = "bloqueada"
            print(f"\nAVISO: {exc}")
            print("Se detienen las ciudades restantes; se continua con lo ya extraido.")
            break
        except Exception as exc:
            per_city[city]["status"] = "error"
            print(f"\nError en {city}: {exc}. Se continua con la siguiente ciudad.")
            city_listings = None

        if city_listings is not None:
            searched.append(city)
            per_city[city]["status"] = "ok"
            per_city[city]["raw"] = len(city_listings)

            for listing in city_listings:
                item_id = listing.get("facebook_item_id")
                if not item_id or item_id in seen_ids:
                    continue
                seen_ids.add(item_id)
                all_listings.append(listing)
                per_city[city]["unique"] += 1

        if index < len(cities):
            pause = random.uniform(*CITY_PAUSE_SECONDS)
            print(f"Pausa de {pause:.0f} s antes de la siguiente ciudad...")
            time.sleep(pause)

    return all_listings, per_city, searched


# ============================================================
# MAIN
# ============================================================

def main():
    args = parse_args()

    cities, settings = resolve_cities(args)
    currency = settings["currency"]

    # Prioridad: --min/--max > rango del estado en locations.json > config/.env
    if args.min is not None:
        min_price = args.min
    elif settings["min_price"] is not None:
        min_price = settings["min_price"]
    else:
        min_price = MIN_PRICE

    if args.max is not None:
        max_price = args.max
    elif settings["max_price"] is not None:
        max_price = settings["max_price"]
    else:
        max_price = MAX_PRICE

    if min_price > max_price:
        raise SystemExit(
            f"Rango invalido: minimo {min_price} es mayor que maximo {max_price}."
        )

    print()
    print("=" * 70)
    print("CARHUNTER")
    print(f"Rango de precio: ${min_price:,} - ${max_price:,} {currency}")
    print(f"Ciudades ({len(cities)}): {', '.join(cities)}")
    print("=" * 70)

    print("\nPreparing database...")
    create_tables()
    run_id, run_started_at = start_run(min_price, max_price, currency)

    print("\nStarting Facebook Marketplace scraper...")
    raw_listings, per_city, searched = scrape_cities(cities)
    print("\nRaw listings (sin duplicados):", len(raw_listings))
    save_raw_listings(raw_listings)

    print("\nNormalizing listings...")
    normalized = normalize_listings(raw_listings)
    print("Normalized:", len(normalized))

    print("\nApplying zone filter...")
    allowed_map = allowed_locations_map(load_locations(required=False))
    normalized, zone_discarded = filter_by_zone(normalized, allowed_map)
    print_zone_report(zone_discarded)
    print("In zone:", len(normalized))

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
        location=searched or cities,
        open_browser=not args.no_open,
        currency=currency,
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
    print()
    print("Anuncios por ciudad (extraidos / nuevos sin duplicar / estado):")
    for city, info in per_city.items():
        print(f"  {city:<16} {info['raw']:>4} / {info['unique']:>4}  {info['status']}")
    print("=" * 70)


if __name__ == "__main__":
    main()
