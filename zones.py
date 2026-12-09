"""
zones.py - Filtro por zona (Facebook mezcla anuncios de otras ciudades).

Funciones puras, sin navegador ni base de datos. Las usan main.py,
market.py y test_zone_filter.py.
"""

import re
import unicodedata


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
