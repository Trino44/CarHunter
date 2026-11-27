"""
filters.py - Decide que anuncios se guardan en la base de datos.

Reglas (en orden):
  1. Precio dentro del rango (MIN_PRICE..MAX_PRICE de config, o el que
     se pase como argumento, ej. desde `python main.py --max 5000`).
  2. Es un vehiculo: el normalizer reconocio una marca, o el titulo contiene
     una palabra de vehiculo (con limites de palabra).
  3. Marca permitida: si TARGET_BRANDS esta vacio, se aceptan TODAS las marcas.
  4. URL de Marketplace valida.
"""

import re
from datetime import date

from config import (
    TARGET_BRANDS,
    MIN_PRICE,
    MAX_PRICE,
)


# Palabras de vehiculo con limites de palabra: "car" no coincide con "card"
# ni "van" con "advance".
VEHICLE_WORDS_RE = re.compile(
    r"\b(car|sedan|suv|coupe|wagon|hatchback|pickup|truck|van|minivan|"
    r"convertible|4x4|4wd|awd)\b",
    re.IGNORECASE,
)


def extract_int_price(text):
    """
    Extracts integer values from price strings or returns integer as-is
    if already parsed upstream.
    """
    if text is None:
        return None

    if isinstance(text, (int, float)):
        val = int(text)
        return val if val >= 0 else None

    text_str = str(text).strip()
    if "free" in text_str.lower():
        return 0

    match = re.search(r"\d[\d,.]*", text_str)
    if not match:
        return None

    num_str = match.group(0)
    num_str = re.sub(r"\.00$", "", num_str)
    num_str = re.sub(r"[\s,.]", "", num_str)

    try:
        val = int(num_str)
        return val if val >= 0 else None
    except ValueError:
        return None


def valid_brand(listing):
    """Marca permitida segun TARGET_BRANDS.

    Si TARGET_BRANDS esta vacio, se aceptan todas las marcas (opcion A).
    Si tiene marcas, solo pasan esas (opcion B, lista blanca).
    """
    if not TARGET_BRANDS:
        return True

    brand = listing.get("brand")
    if not brand:
        return False

    target_brands_lower = {b.lower().strip() for b in TARGET_BRANDS}
    return brand.lower().strip() in target_brands_lower


def valid_price(listing, min_price=MIN_PRICE, max_price=MAX_PRICE):
    """Valida que el precio este entre min_price y max_price.

    Guarda el precio como entero en el anuncio.
    Ya no intenta sacar el precio del titulo: el scraper descarta los
    anuncios sin precio, y ese respaldo podia confundir el ano con el precio.
    """
    price_int = extract_int_price(listing.get("price"))

    if price_int is None:
        return False

    listing["price"] = price_int

    return min_price <= price_int <= max_price


def valid_vehicle(listing):
    """Es un vehiculo si el normalizer reconocio una marca o si el titulo
    contiene una palabra de vehiculo."""
    if listing.get("brand"):
        return True

    title = (
        listing.get("title_clean")
        or listing.get("title_raw")
        or listing.get("title")
        or ""
    )

    return bool(VEHICLE_WORDS_RE.search(title))


def filter_listing(listing, min_price=MIN_PRICE, max_price=MAX_PRICE):
    """Aplica las reglas a un anuncio. Devuelve True si se debe guardar."""
    if not valid_price(listing, min_price, max_price):
        return False

    if not valid_vehicle(listing):
        return False

    if not valid_brand(listing):
        return False

    url = listing.get("url")
    if not url or "/marketplace/item/" not in url:
        return False

    listing["date_extracted"] = date.today().isoformat()
    return True


def filter_listings(listings, min_price=MIN_PRICE, max_price=MAX_PRICE):
    """Filters a list of listing dictionaries and logs individual record errors."""
    results = []
    for listing in listings:
        try:
            if filter_listing(listing, min_price, max_price):
                results.append(listing)
        except Exception as exc:
            item_id = listing.get("facebook_item_id", "Unknown ID")
            print(f"Filter error on item {item_id}: {exc}")

    return results
