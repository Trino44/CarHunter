"""
test_parsing.py - Prueba OFFLINE del parseo de tarjetas.
No abre navegador, no usa auth_state.json, no toca la base de datos.
Usa aria-labels reales capturados con debug_cards.py.
"""

from scraper import extract_aria_metadata, find_title, is_price_string


class FakeLink:
    def __init__(self, aria):
        self._aria = aria

    def get_attribute(self, name):
        return self._aria if name == "aria-label" else None


ARIA_CASES = [
    (
        "2016 Ford explorer, US$3,800, Canutillo, TX, publicación 1422907153164854",
        {"title": "2016 Ford explorer", "price": "US$3,800", "original_price": None,
         "location": "Canutillo, TX", "facebook_item_id": "1422907153164854"},
    ),
    (
        "2019 GMC terrain SLT Sport Utility 4D, US$11,490, El Paso, TX, publicación 3718652321619000",
        {"title": "2019 GMC terrain SLT Sport Utility 4D", "price": "US$11,490", "original_price": None,
         "location": "El Paso, TX", "facebook_item_id": "3718652321619000"},
    ),
    (
        "2019 Mazda mx-5 miata Club, US$480, El Paso, TX, publicación 1149634127308888",
        {"title": "2019 Mazda mx-5 miata Club", "price": "US$480", "original_price": None,
         "location": "El Paso, TX", "facebook_item_id": "1149634127308888"},
    ),
    (
        "2019 Nissan altima 2.5 SV Sedan 4D, US$9,500, reducido de US$10,000, El Paso, TX, anuncio 1136227782680956",
        {"title": "2019 Nissan altima 2.5 SV Sedan 4D", "price": "US$9,500", "original_price": "US$10,000",
         "location": "El Paso, TX", "facebook_item_id": "1136227782680956"},
    ),
    (
        "2015 Honda civic LX, US$6,500, El Paso, TX, listing 123456789",
        {"title": "2015 Honda civic LX", "price": "US$6,500", "original_price": None,
         "location": "El Paso, TX", "facebook_item_id": "123456789"},
    ),
    (
        "2010 Toyota corolla, US$5,000, reduced from US$5,500, Horizon City, TX, listing 987654321",
        {"title": "2010 Toyota corolla", "price": "US$5,000", "original_price": "US$5,500",
         "location": "Horizon City, TX", "facebook_item_id": "987654321"},
    ),
    (
        "Free car parts, Free, El Paso, TX, publicación 555",
        {"title": "Free car parts", "price": "Free", "original_price": None,
         "location": "El Paso, TX", "facebook_item_id": "555"},
    ),
    (
        "Just listed, 2019 Hyundai kona SE, US$6,500, El Paso, TX, publicación 2647188722389158",
        {"title": "2019 Hyundai kona SE", "price": "US$6,500", "original_price": None,
         "location": "El Paso, TX", "facebook_item_id": "2647188722389158"},
    ),
    # --- Mexico (MX$) ---
    (
        "Just listed, 2018 Kia Optima, MX$240,000, Soledad de Graciano Sánchez, SLP, listing 2124573641559479",
        {"title": "2018 Kia Optima", "price": "MX$240,000", "original_price": None,
         "location": "Soledad de Graciano Sánchez, SLP", "facebook_item_id": "2124573641559479"},
    ),
    (
        "Just listed, 2017 Jeep Grand Cherokee, MX$150,000, reduced from MX$160,000, Juárez, Chih, listing 1088407347593159",
        {"title": "2017 Jeep Grand Cherokee", "price": "MX$150,000", "original_price": "MX$160,000",
         "location": "Juárez, Chih", "facebook_item_id": "1088407347593159"},
    ),
    (
        "2014 Dodge Durango, MX$138,000, Soledad de Graciano Sánchez, SLP, publicación 1096509166736280",
        {"title": "2014 Dodge Durango", "price": "MX$138,000", "original_price": None,
         "location": "Soledad de Graciano Sánchez, SLP", "facebook_item_id": "1096509166736280"},
    ),
]

TITLE_CASES = [
    (["US$3,800", "2016 Ford explorer", "Canutillo, TX"], "2016 Ford explorer"),
    (["US$9,500", "US$10,000", "2019 Nissan altima 2.5 SV Sedan 4D", "El Paso, TX"],
     "2019 Nissan altima 2.5 SV Sedan 4D"),
    (["US$4,800", "123K miles", "2012 Honda Civic LX"], "2012 Honda Civic LX"),
    (["Free", "2005 Chevy Silverado"], "2005 Chevy Silverado"),
    (["Recién publicado", "MX$240,000", "2018 Kia Optima", "Soledad de Graciano Sánchez, SLP"],
     "2018 Kia Optima"),
]

PRICE_STRING_CASES = [
    ("US$4,800", True), ("$4,800", True), ("USD 4800", True), ("Free", True),
    ("2016 Ford explorer", False), ("El Paso, TX", False),
    ("MX$240,000", True), ("MXN 240000", True),
]


def main():
    failures = 0

    print("=== extract_aria_metadata ===")
    for aria, expected in ARIA_CASES:
        result = extract_aria_metadata(FakeLink(aria))
        ok = result == expected
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {aria[:60]}...")
        if not ok:
            print(f"    esperado: {expected}")
            print(f"    obtenido: {result}")

    print("\n=== find_title ===")
    for lines, expected in TITLE_CASES:
        result = find_title(lines, None)
        ok = result == expected
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {lines} -> {result!r}")

    print("\n=== is_price_string ===")
    for text, expected in PRICE_STRING_CASES:
        result = is_price_string(text)
        ok = result == expected
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {text!r} -> {result}")

    total = len(ARIA_CASES) + len(TITLE_CASES) + len(PRICE_STRING_CASES)
    print(f"\nResultado: {total - failures}/{total} OK")


if __name__ == "__main__":
    main()
