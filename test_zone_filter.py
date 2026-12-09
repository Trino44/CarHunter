"""
test_zone_filter.py - Prueba OFFLINE del filtro por zona (filter_by_zone).
No abre navegador ni toca la base de datos.
"""

import json

from zones import allowed_locations_map, filter_by_zone

with open("locations.json", "r", encoding="utf-8") as file:
    ALLOWED_MAP = allowed_locations_map(json.load(file))

# (search_location, location, se_queda)
CASES = [
    ("sanluispotosi", "San Luis Potosí, SLP", True),
    ("sanluispotosi", "Soledad de Graciano Sánchez, SLP", True),
    ("sanluispotosi", "Irapuato, Gto", False),
    ("sanluispotosi", "Tlalnepantla de Baz, Edomex", False),
    ("ciudadjuarez", "Juárez, Chih", True),
    ("ciudadjuarez", "Juárez, Chih.", True),
    ("ciudadjuarez", "El Paso, TX", False),
    ("sanluispotosi", None, False),
    ("elpaso", "Anthony, NM", True),
]


def main():
    failures = 0

    print(f"allowed_locations: {ALLOWED_MAP}\n")

    for index, (city, location, expected) in enumerate(CASES, start=1):
        listing = {"facebook_item_id": str(index), "search_location": city, "location": location}
        kept, _ = filter_by_zone([listing], ALLOWED_MAP)
        result = bool(kept)
        ok = result == expected
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {city} + {location!r} -> "
              f"{'se queda' if result else 'se descarta'}")

    # Todos juntos: conteo por ciudad y que no se altere el orden de los conservados
    listings = [
        {"facebook_item_id": str(i), "search_location": c, "location": l}
        for i, (c, l, _) in enumerate(CASES, start=1)
    ]
    kept, discarded = filter_by_zone(listings, ALLOWED_MAP)
    expected_kept = [str(i) for i, (_, _, keep) in enumerate(CASES, start=1) if keep]
    expected_discarded = {
        "sanluispotosi": ["Irapuato, Gto", "Tlalnepantla de Baz, Edomex", None],
        "ciudadjuarez": ["El Paso, TX"],
    }
    ok = [l["facebook_item_id"] for l in kept] == expected_kept and discarded == expected_discarded
    failures += 0 if ok else 1
    print(f"[{'OK' if ok else 'FALLO'}] lote completo: {len(kept)} se quedan, "
          f"descartados por ciudad {discarded}")

    total = len(CASES) + 1
    print(f"\nResultado: {total - failures}/{total} OK")


if __name__ == "__main__":
    main()
