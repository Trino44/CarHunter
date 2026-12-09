"""
test_dealer_parser.py - Prueba OFFLINE de dealer_parser.py y de las ofertas de
dealers en market.py. Datos falsos; no abre navegador ni toca la base de datos.
"""

from dealer_parser import parse_dealer_post
from market import analyze, find_dealer_prospects

EQUINOX = (
    "2019 Chevrolet Equinox LS #3392\nTÍTULO LIMPIO/ CLEAN TITLE\n$5,000 \n o $100,000 \n"
    "Americano se registra en \n o se puede importar por pedimento VU nacional por aduana $43,500 \n"
    "O fronterizo VF $22,500 \nWhatsapp Business +1 000-000-0000\n"
    "0000 Calle Ejemplo, El Paso, TX Ver menos"
)
SILVERADO = (
    "2020 Chevrolet Silverado 1500 #0674\nTÍTULO LIMPIO/ CLEAN TITLE\n$10,500 \n o $210,000 \n"
    "Whatsapp Business +1 000-000-0000\n0000 Calle Ejemplo, El Paso, TX Ver menos"
)
TACOMA = "2001 Toyota Tacoma #2826\nTÍTULO LIMPIO/ CLEAN TITLE… Ver más"
ATLAS = (
    "2018 Volkswagen Atlas Sport #4903\n$8,000 🇺🇸 o $156,000 🇲🇽\n"
    "Americano se registra en 🇺🇸 o se puede importar por pedimento VU nacional por aduana $41,000 🇲🇽\n"
    "O fronterizo VF $22,500 🇲🇽"
)
PROMO = (
    "¡Seguimos rematando vehículos este martes 8 de diciembre!\n"
    "¿Cuál te quieres llevar? Te leo en los comentarios"
)

# (nombre, texto, valores esperados; None = la publicacion no es un carro)
CASES = [
    ("Equinox", EQUINOX, {
        "title": "2019 Chevrolet Equinox LS", "stock_number": "3392", "year": 2019,
        "brand": "chevrolet", "model": "equinox",
        "price_usd": 5000, "price_mxn": 100000, "vu_nacional_mxn": 43500,
        "vf_fronterizo_mxn": 22500, "costo_nacional_mxn": 143500,
        "title_status": "clean", "truncated": False,
    }),
    ("Silverado", SILVERADO, {
        "stock_number": "0674", "year": 2020, "brand": "chevrolet",
        "price_usd": 10500, "price_mxn": 210000, "vu_nacional_mxn": None,
        "vf_fronterizo_mxn": None, "costo_nacional_mxn": None,
        "title_status": "clean", "truncated": False,
    }),
    ("Tacoma", TACOMA, {
        "stock_number": "2826", "year": 2001, "brand": "toyota", "model": "tacoma",
        "price_usd": None, "price_mxn": None, "costo_nacional_mxn": None,
        "title_status": "clean", "truncated": True,
    }),
    ("Atlas", ATLAS, {
        "title": "2018 Volkswagen Atlas Sport", "stock_number": "4903", "year": 2018,
        "brand": "volkswagen", "model": "atlas",
        "price_usd": 8000, "price_mxn": 156000, "vu_nacional_mxn": 41000,
        "vf_fronterizo_mxn": 22500, "costo_nacional_mxn": 197000, "truncated": False,
    }),
    ("Promo", PROMO, None),
]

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
ALLOWED_MAP = {"sanluispotosi": ["SLP"], "ciudadjuarez": ["Chih"]}


def slp(fid, price, year=2019, model="equinox"):
    return {
        "facebook_item_id": fid, "url": f"https://www.facebook.com/marketplace/item/{fid}/",
        "title": f"{year} Chevrolet {model}", "price": price, "currency": "MXN",
        "search_location": "sanluispotosi", "location": "San Luis Potosí, SLP",
        "year": year, "brand": "chevrolet", "model": model,
    }


def offer_from(text, **extra):
    offer = parse_dealer_post(text)
    offer.update(dealer_name="Dealer de prueba",
                 dealer_url="https://www.facebook.com/profile.php?id=1",
                 location="El Paso, TX", **extra)
    return offer


def main():
    results = []

    def check(name, got, expected):
        ok = got == expected
        results.append(ok)
        print(f"[{'OK' if ok else 'FALLO'}] {name}: obtenido={got!r}"
              + ("" if ok else f" esperado={expected!r}"))

    # --- Parser
    for name, text, expected in CASES:
        parsed = parse_dealer_post(text)
        if expected is None:
            check(f"{name}: no es carro", parsed, None)
            continue
        if parsed is None:
            check(f"{name}: parseado", None, "dict")
            continue
        for key, value in expected.items():
            check(f"{name}.{key}", parsed.get(key), value)

    # --- Privacidad: sin telefono, WhatsApp ni direccion en el texto guardado
    saved_text = parse_dealer_post(EQUINOX)["post_text"]
    check("post_text sin telefono", "000-000-0000" in saved_text, False)
    check("post_text sin WhatsApp", "whatsapp" in saved_text.lower(), False)
    check("post_text sin direccion", "Calle Ejemplo" in saved_text, False)
    check("post_text sin banderas", "🇺🇸" in parse_dealer_post(ATLAS)["post_text"], False)

    # --- Market con ofertas de dealer
    # Grupo Chevrolet Equinox 2017-2019 en SLP: 180k, 200k, 220k -> mediana 200,000
    rows = [slp("s1", 180000), slp("s2", 200000, year=2018), slp("s3", 220000, year=2017)]
    offers = [
        offer_from(EQUINOX),        # costo 143,500 -> ganancia 200,000-143,500-10,000 = 46,500
        offer_from(SILVERADO),      # sin VU -> pedir cotizacion
        offer_from(TACOMA),         # truncada sin precio -> no se lista
        offer_from(ATLAS),          # sin grupo en SLP -> no es prospecto
    ]
    result = analyze(rows, COSTS, ALLOWED_MAP, offers)
    dealer = [p for p in result["prospects"] if p["source"] == "dealer"]
    check("dealer prospecto (stock, ganancia)",
          [(p["offer"]["stock_number"], p["ganancia_estimada"], p["costos_completos"]) for p in dealer],
          [("3392", 46500, False)])
    check("pedir cotizacion VU (solo Silverado)",
          [q["offer"]["stock_number"] for q in result["dealer_quotes"]], ["0674"])
    check("truncada sin precio no se lista",
          "2826" in [p["offer"]["stock_number"] for p in dealer]
          + [q["offer"]["stock_number"] for q in result["dealer_quotes"]], False)

    # Con todos los costos: 46,500 - 5,000 - 8,000 - 5% de 200,000 = 23,500
    full = dict(COSTS, tramites_slp=5000, reacondicionamiento=8000, colchon_porcentaje=5)
    groups = analyze(rows, full, ALLOWED_MAP)["groups"]
    prospects, _ = find_dealer_prospects([offer_from(EQUINOX)], groups, full)
    check("dealer con todos los costos",
          [(p["ganancia_estimada"], p["costos_completos"]) for p in prospects], [(23500, True)])

    # Bajo ganancia_minima no aparece (meta 50,000 > 46,500)
    prospects, _ = find_dealer_prospects([offer_from(EQUINOX)], groups, dict(COSTS, ganancia_minima=50000))
    check("dealer bajo ganancia_minima no aparece", prospects, [])

    # Sin referencia en SLP: ofertas con VU cuyo grupo tiene < minimo_anuncios_venta (3).
    # Atlas: 2 anuncios en SLP (190k, 210k -> mediana 200k); Tacoma completa: 0 anuncios.
    # Equinox (3 anuncios) no aparece; Silverado (sin VU) tampoco. Orden: costo puesto asc.
    tacoma_full = ("2001 Toyota Tacoma #2826\n$3,000 o $60,000\n"
                   "Se puede importar por pedimento VU nacional por aduana $30,000")
    weak_rows = rows + [
        dict(slp("a1", 190000, year=2018, model="atlas"), title="2018 Volkswagen Atlas", brand="volkswagen"),
        dict(slp("a2", 210000, year=2019, model="atlas"), title="2019 Volkswagen Atlas", brand="volkswagen"),
    ]
    weak = analyze(weak_rows, COSTS, ALLOWED_MAP, [
        offer_from(EQUINOX), offer_from(SILVERADO), offer_from(ATLAS), offer_from(tacoma_full),
    ])["dealer_no_reference"]
    check("sin referencia en SLP (stock, anuncios SLP, mediana, costo puesto)",
          [(r["offer"]["stock_number"], r["n_venta"], r["mediana_venta"], r["costo_puesto"]) for r in weak],
          [("2826", 0, None, 90000 + 10000), ("4903", 2, 200000, 197000 + 10000)])

    print(f"\nResultado: {sum(results)}/{len(results)} OK")


if __name__ == "__main__":
    main()
