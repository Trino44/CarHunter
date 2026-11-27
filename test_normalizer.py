"""
test_normalizer.py - Prueba OFFLINE de marca/modelo/año y filtros.
No abre navegador ni toca la base de datos.
"""

from normalizer import normalize_listing
from filters import valid_vehicle

CASES = [
    ("2016 Ford explorer", "ford", "explorer", 2016),
    ("2019 Ford f150 king ranch", "ford", "f-150", 2019),
    ("2019 GMC terrain SLT Sport Utility 4D", "gmc", "terrain", 2019),
    ("2016 Dodge charger SRT 392 Sedan 4D", "dodge", "charger", 2016),
    ("2019 Mazda mx-5 miata Club", "mazda", "mx-5", 2019),
    ("2019 Nissan altima 2.5 SV Sedan 4D", "nissan", "altima", 2019),
    ("2018 Land Rover Range Rover", "land rover", "range rover", 2018),
    ("2017 Ford mustang V6 Coupe 2D", "ford", "mustang", 2017),
    ("2018 Genesis g80 3.8 Sedan 4D", "genesis", "g80", 2018),
    ("2016 Nissan murano SL (2017.5) Sport Utility 4D", "nissan", "murano", 2016),
    ("2018 Nissan rogue", "nissan", "rogue", 2018),
    ("2013 Buick verano Sedan 4D", "buick", "verano", 2013),
    ("2017 Buick Encore", "buick", "encore", 2017),
    ("2016 Mazda cx-5", "mazda", "cx-5", 2016),
    ("2012 Chevy silverado 1500", "chevrolet", "silverado", 2012),
    ("2014 Jeep grand cherokee Laredo", "jeep", "grand cherokee", 2014),
]


def main():
    failures = 0

    for title, brand, model, year in CASES:
        result = normalize_listing({
            "title": title,
            "url": "https://www.facebook.com/marketplace/item/1/",
            "facebook_item_id": "1",
        })
        got = (result.get("brand"), result.get("model"), result.get("year"))
        expected = (brand, model, year)
        vehicle = valid_vehicle(result)
        ok = got == expected and vehicle
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FALLO'}] {title!r} -> {got} vehiculo={vehicle}")
        if not ok:
            print(f"    esperado: {expected} vehiculo=True")

    print(f"\nResultado: {len(CASES) - failures}/{len(CASES)} OK")


if __name__ == "__main__":
    main()
