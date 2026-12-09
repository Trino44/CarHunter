"""
test_market.py - Prueba OFFLINE del analisis de mercado (market.py).
Datos falsos; no abre navegador ni toca la base de datos.
"""

from market import (
    analyze,
    build_groups,
    confidence,
    find_prospects,
    median,
    select_market_listings,
    year_range,
)

ALLOWED_MAP = {"sanluispotosi": ["SLP"], "ciudadjuarez": ["Chih"]}

COSTS = {
    "ciudad_venta": "sanluispotosi",
    "ciudad_compra": "ciudadjuarez",
    "moneda": "MXN",
    "madrina": 10000,
    "tramites_slp": None,
    "reacondicionamiento": None,
    "colchon_porcentaje": None,
    "ganancia_minima": 15000,
    "anios_por_grupo": 3,
    "minimo_anuncios_venta": 3,
    "minimo_anuncios_compra": 2,
}

FULL_COSTS = dict(COSTS, tramites_slp=5000, reacondicionamiento=8000, colchon_porcentaje=5)

SLP = ("sanluispotosi", "San Luis Potosí, SLP")
JRZ = ("ciudadjuarez", "Juárez, Chih")


def car(fid, city, price, year=2016, model="Versa", description=None, currency="MXN", location=None):
    return {
        "facebook_item_id": fid,
        "url": f"https://www.facebook.com/marketplace/item/{fid}/",
        "title": f"{year} Nissan {model}",
        "price": price,
        "currency": currency,
        "search_location": city[0],
        "location": location or city[1],
        "year": year,
        "brand": "Nissan",
        "model": model,
        "description": description,
    }


ROWS = [
    # Grupo Nissan Versa 2014-2016
    car("s1", SLP, 200000, year=2016),
    car("s2", SLP, 210000, year=2015),
    car("s3", SLP, 220000, year=2016),
    car("j1", JRZ, 150000),
    car("j2", JRZ, 170000, year=2014),
    car("j3", JRZ, 190000),                                         # ganancia 10,000 < meta
    # Deben quedar fuera
    car("x1", SLP, 60000, location="Irapuato, Gto"),                # fuera de zona
    car("x2", JRZ, 100000, location="El Paso, TX"),                 # fuera de zona
    car("x3", JRZ, 100000, description="Solo enganche y pagos"),    # alerta bait
    car("x4", JRZ, 100000, model=None),                             # sin modelo
    car("x5", JRZ, 9000, currency="USD"),                           # otra moneda
    # Grupo Nissan Versa 2017-2019 solo en SLP
    car("s4", SLP, 260000, year=2017),
]


def main():
    results = []

    def check(name, got, expected):
        ok = got == expected
        results.append(ok)
        print(f"[{'OK' if ok else 'FALLO'}] {name}: obtenido={got!r}"
              + ("" if ok else f" esperado={expected!r}"))

    # Rangos de anios
    check("rango 2016", year_range(2016, 3), (2014, 2016))
    check("rango 2017", year_range(2017, 3), (2017, 2019))
    check("rango 2014", year_range(2014, 3), (2014, 2016))
    check("rango 2022", year_range(2022, 3), (2020, 2022))

    # Medianas
    check("mediana impar", median([3, 1, 2]), 2)
    check("mediana par", median([150000, 170000]), 160000)
    check("mediana vacia", median([]), None)

    # Exclusiones: zona, bait, sin modelo, moneda
    kept, discarded = select_market_listings(ROWS, COSTS, ALLOWED_MAP)
    kept_ids = sorted(l["facebook_item_id"] for l in kept)
    check("fuera de zona descartados", sorted(discarded.items()),
          [("ciudadjuarez", ["El Paso, TX"]), ("sanluispotosi", ["Irapuato, Gto"])])
    check("otra moneda descartada", "x5" in kept_ids, False)

    groups = {(g["model"], g["years"]): g for g in build_groups(kept, COSTS)}
    versa = groups[("Versa", "2014–2016")]
    check("n_venta (sin fuera de zona)", versa["n_venta"], 3)
    check("n_compra (sin bait ni sin modelo)", versa["n_compra"], 3)
    check("mediana_venta", versa["mediana_venta"], 210000)
    check("mediana_compra", versa["mediana_compra"], 170000)
    check("precio_min_compra", versa["precio_min_compra"], 150000)
    check("ganancia_bruta con madrina", versa["ganancia_bruta"], 210000 - 170000 - 10000)
    check("ganancia_neta None si falta costo", versa["ganancia_neta"], None)
    check("confianza media", versa["confianza"], "media")
    check("grupo 2017-2019 solo SLP", (groups[("Versa", "2017–2019")]["n_compra"],
                                       groups[("Versa", "2017–2019")]["ganancia_bruta"]), (0, None))

    # Falta UN costo -> neta None
    one_missing = dict(FULL_COSTS, reacondicionamiento=None)
    g1 = {(g["model"], g["years"]): g for g in build_groups(kept, one_missing)}[("Versa", "2014–2016")]
    check("neta None con un costo faltante", g1["ganancia_neta"], None)

    # Todos los costos -> neta correcta: 30000 - 5000 - 8000 - 5% de 210000
    g2 = {(g["model"], g["years"]): g for g in build_groups(kept, FULL_COSTS)}[("Versa", "2014–2016")]
    check("neta con todos los costos", g2["ganancia_neta"], 30000 - 5000 - 8000 - 10500)

    # Confianza
    check("confianza alta", confidence(6, 4, COSTS), "alta")
    check("confianza media (5,4)", confidence(5, 4, COSTS), "media")
    check("confianza baja", confidence(3, 1, COSTS), "baja")

    # Prospectos (solo costos capturados: madrina)
    prospects = find_prospects(kept, list(groups.values()), COSTS)
    check("prospectos y ganancias",
          [(p["listing"]["facebook_item_id"], p["ganancia_estimada"], p["costos_completos"]) for p in prospects],
          [("j1", 50000, False), ("j2", 30000, False)])
    check("prospecto bajo ganancia_minima no aparece",
          "j3" in [p["listing"]["facebook_item_id"] for p in prospects], False)

    # Prospectos con todos los costos: j1 = 210000-150000-10000-5000-8000-10500
    full = find_prospects(kept, build_groups(kept, FULL_COSTS), FULL_COSTS)
    check("prospectos con todos los costos",
          [(p["listing"]["facebook_item_id"], p["ganancia_estimada"], p["costos_completos"]) for p in full],
          [("j1", 26500, True)])

    # analyze completo
    result = analyze(ROWS, COSTS, ALLOWED_MAP)
    check("ranking (grupos comparables)", [(g["model"], g["years"]) for g in result["ranking"]],
          [("Versa", "2014–2016")])
    check("solo en SLP", [(g["model"], g["years"]) for g in result["only_sale"]],
          [("Versa", "2017–2019")])
    check("costos faltantes", result["missing_costs"],
          ["tramites_slp", "reacondicionamiento", "colchon_porcentaje"])

    print(f"\nResultado: {sum(results)}/{len(results)} OK")


if __name__ == "__main__":
    main()
