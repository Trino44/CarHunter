"""
test_market.py - Prueba OFFLINE del analisis de mercado (market.py).
Datos falsos; no abre navegador ni toca la base de datos.
"""

from alerts import compute_alerts, is_filler_price
from market import (
    analyze,
    build_groups,
    confidence,
    confidence_factor,
    estimated_vu,
    expected_sale_price,
    find_prospects,
    median,
    rank_investments,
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
    "descuento_negociacion_pct": 7,     # precio esperado en SLP = mediana x 0.93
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
    car("j3", JRZ, 190000),                                         # ganancia negativa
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
    check("precio esperado (mediana -7%)", versa["precio_esperado_venta"], 195300)
    check("precio esperado 166,000 -> 154,380", expected_sale_price(166000, COSTS), 154380)
    check("ganancia_bruta con negociacion y madrina", versa["ganancia_bruta"], 195300 - 170000 - 10000)
    check("ganancia_neta None si falta costo", versa["ganancia_neta"], None)
    check("confianza media", versa["confianza"], "media")
    check("grupo 2017-2019 solo SLP", (groups[("Versa", "2017–2019")]["n_compra"],
                                       groups[("Versa", "2017–2019")]["ganancia_bruta"]), (0, None))

    # Falta UN costo -> neta None
    one_missing = dict(FULL_COSTS, reacondicionamiento=None)
    g1 = {(g["model"], g["years"]): g for g in build_groups(kept, one_missing)}[("Versa", "2014–2016")]
    check("neta None con un costo faltante", g1["ganancia_neta"], None)

    # Todos los costos -> neta: 15300 - 5000 - 8000 - 5% de 195300 (precio esperado)
    g2 = {(g["model"], g["years"]): g for g in build_groups(kept, FULL_COSTS)}[("Versa", "2014–2016")]
    check("neta con todos los costos", g2["ganancia_neta"], 15300 - 5000 - 8000 - 9765)

    # Confianza
    check("confianza alta", confidence(6, 4, COSTS), "alta")
    check("confianza media (5,4)", confidence(5, 4, COSTS), "media")
    check("confianza baja", confidence(3, 1, COSTS), "baja")

    # Prospectos (solo costos capturados: madrina)
    prospects = find_prospects(kept, list(groups.values()), COSTS)
    check("prospectos y ganancias",
          [(p["listing"]["facebook_item_id"], p["ganancia_estimada"], p["costos_completos"]) for p in prospects],
          [("j1", 35300, False), ("j2", 15300, False)])
    check("prospecto bajo ganancia_minima no aparece",
          "j3" in [p["listing"]["facebook_item_id"] for p in prospects], False)

    # Prospectos con todos los costos (meta 10,000): j1 = 195300-150000-10000-5000-8000-9765
    full_10k = dict(FULL_COSTS, ganancia_minima=10000)
    full = find_prospects(kept, build_groups(kept, full_10k), full_10k)
    check("prospectos con todos los costos",
          [(p["listing"]["facebook_item_id"], p["ganancia_estimada"], p["costos_completos"]) for p in full],
          [("j1", 12535, True)])

    # analyze completo
    result = analyze(ROWS, COSTS, ALLOWED_MAP)
    check("ranking (grupos comparables)", [(g["model"], g["years"]) for g in result["ranking"]],
          [("Versa", "2014–2016")])
    check("solo en SLP", [(g["model"], g["years"]) for g in result["only_sale"]],
          [("Versa", "2017–2019")])
    check("costos faltantes", result["missing_costs"],
          ["tramites_slp", "reacondicionamiento", "colchon_porcentaje"])

    # ---------------- TOP PARA INVERTIR ----------------
    # Confianza por n_venta (factores de costos.json; por defecto 0.4/0.6/0.8/1.0, VU est. x0.85)
    check("factor n_venta=1", confidence_factor(1, COSTS), 0.4)
    check("factor n_venta=2", confidence_factor(2, COSTS), 0.6)
    check("factor n_venta=4", confidence_factor(4, COSTS), 0.8)
    check("factor n_venta=6", confidence_factor(6, COSTS), 1.0)
    check("factor n_venta=6 con VU estimado", confidence_factor(6, COSTS, vu_estimated=True), 0.85)
    check("factor ajustable en costos.json",
          confidence_factor(1, dict(COSTS, factores_confianza={"n_venta_1": 0.3})), 0.3)

    # March 2020-2022: 6 anuncios en SLP a 200,000 (esperado 186,000)
    # Sentra 2017-2019: 1 anuncio en SLP a 270,000 (esperado 251,100)
    inv_rows = [car(f"m{i}", SLP, 200000, year=2021, model="March") for i in range(6)] + [
        car("n1", SLP, 270000, year=2018, model="Sentra"),
        car("jm", JRZ, 120000, year=2021, model="March"),     # puesto 130k -> gan 56k x1.0
        car("jn", JRZ, 150000, year=2018, model="Sentra"),    # puesto 160k -> gan 91.1k x0.4 = 36,440
        car("jx", JRZ, 195000, year=2021, model="March"),     # puesto 205k -> negativa: excluido
    ]

    def dealer(stock, price_mxn, vu):
        return {"dealer_name": "Dealer X", "dealer_url": "https://www.facebook.com/profile.php?id=1",
                "stock_number": stock, "title": "2021 Nissan March", "year": 2021,
                "brand": "Nissan", "model": "March", "price_mxn": price_mxn, "vu_nacional_mxn": vu,
                "costo_nacional_mxn": price_mxn + vu if vu is not None else None}

    offers = [
        dealer("d1", 85000, 40000),   # puesto 135k -> gan 51k x1.0
        dealer("d2", 70000, 60000),   # puesto 140k -> gan 46k x1.0
        dealer("d3", 90000, None),    # VU estimado 50k -> puesto 150k -> gan 36k x0.85 = 30,600
    ]
    inv_kept, _ = select_market_listings(inv_rows, COSTS, ALLOWED_MAP)
    inv_groups = build_groups(inv_kept, COSTS)

    check("VU estimado = mediana de VU publicados", estimated_vu(offers), 50000)

    ranked = rank_investments(inv_kept, offers, inv_groups, COSTS)

    def ident(c):
        return c["item"].get("facebook_item_id") or c["item"].get("stock_number")

    check("orden por puntaje (Sentra con mas ganancia y 1 anuncio queda abajo)",
          [(ident(c), c["ganancia"], round(c["puntaje"])) for c in ranked],
          [("jm", 56000, 56000), ("d1", 51000, 51000), ("d2", 46000, 46000),
           ("jn", 91100, 36440), ("d3", 36000, 30600)])
    d3 = [c for c in ranked if ident(c) == "d3"][0]
    check("candidato (c) con VU estimado",
          (d3["vu"], d3["vu_estimado"], d3["costo_compra"], d3["costo_puesto"], d3["confianza"]),
          (50000, True, 140000, 150000, 0.85))
    check("ganancia negativa excluida", "jx" in [ident(c) for c in ranked], False)
    jm = ranked[0]
    check("retorno % y faltan costos", (round(jm["retorno_pct"], 2), jm["faltan_costos"]),
          (round(56000 / 130000 * 100, 2), ["tramites_slp", "reacondicionamiento", "colchon_porcentaje"]))

    budget = rank_investments(inv_kept, offers, inv_groups, dict(COSTS, presupuesto_max=135000))
    check("presupuesto_max 135,000", [ident(c) for c in budget], ["jm", "d1"])

    top = analyze(inv_rows, COSTS, ALLOWED_MAP, offers)["top"]
    check("analyze: top (maximo 5) en orden de puntaje", [ident(c) for c in top], ["jm", "d1", "d2", "jn", "d3"])

    # ---------------- PRECIO DE RELLENO ----------------
    for price in (77777, 111111, 222222, 123456, 12345, 1234567, 987654, 500, 1000):
        check(f"relleno {price}", is_filler_price(price), True)
    for price in (150000, 1001, 123457, 135000, 99000):
        check(f"precio real {price}", is_filler_price(price), False)
    check("alerta filler_price",
          [a["code"] for a in compute_alerts(car("f0", JRZ, 111111))], ["filler_price"])
    check("relleno bajo no se marca como enganche",
          [a["code"] for a in compute_alerts(car("f0", JRZ, 1, year=2022))], ["filler_price"])

    # Excluidos de medianas/grupos (SLP 111,111) y de prospectos (Juarez 12,345)
    filler_rows = ROWS + [car("f1", SLP, 111111), car("f2", JRZ, 12345)]
    fr = analyze(filler_rows, COSTS, ALLOWED_MAP)
    fv = {(g["model"], g["years"]): g for g in fr["groups"]}[("Versa", "2014–2016")]
    check("relleno fuera de medianas", (fv["n_venta"], fv["n_compra"], fv["mediana_venta"], fv["mediana_compra"]),
          (3, 3, 210000, 170000))
    check("relleno fuera de prospectos", "f2" in [p["listing"]["facebook_item_id"] for p in fr["prospects"]], False)

    # Excluido del Top 5 (Juarez 123,456 seria #1 con 52,544 de ganancia)
    ft = analyze(inv_rows + [car("f3", JRZ, 123456, year=2021, model="March")], COSTS, ALLOWED_MAP, offers)["top"]
    check("relleno fuera del Top 5", [ident(c) for c in ft], ["jm", "d1", "d2", "jn", "d3"])

    print(f"\nResultado: {sum(results)}/{len(results)} OK")


if __name__ == "__main__":
    main()
