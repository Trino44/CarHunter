"""
test_status_checker.py - Prueba OFFLINE de status_checker.classify_status y de
la velocidad de venta en market.py. Textos sinteticos; sin navegador ni BD.
"""

from datetime import datetime, timedelta

from market import build_groups, velocity_stats
from status_checker import classify_status, listing_snippet

ITEM_URL = "https://www.facebook.com/marketplace/item/123/"

NAV = """Marketplace
Explorar todo
Notificaciones
Bandeja de entrada
Compra
Venta
Crear publicación
Categorías
Vehículos
Viviendas en venta
Grupos de compraventa"""

FICHA = """Información sobre este vehículo
98,000 millas
Transmisión automática
Descripción del vendedor
Único dueño, todo pagado.
San Luis Potosí, SLP · La ubicación es aproximada"""

SELLER_AND_SUGGESTIONS = """Información del vendedor
Juan Vendedor
Sugerencias de hoy
$150,000
Vendido
2017 Nissan Versa
Pendiente
2016 Chevrolet Aveo"""


def page(head):
    return "\n".join([NAV, head, FICHA, SELLER_AND_SUGGESTIONS])


ACTIVE = page("2018 Nissan Sentra\n$166,000\nPublicado hace 3 días en San Luis Potosí, SLP\nEnviar mensaje")
SOLD = page("2018 Nissan Sentra\nVendido\n$166,000\nPublicado hace 9 días en San Luis Potosí, SLP")
SOLD_EN = page("2018 Nissan Sentra\n$166,000 · Sold\nListed 9 days ago\nMessage")
PENDING = page("2018 Nissan Sentra\n$166,000 · Pendiente\nPublicado hace 5 días\nEnviar mensaje")
UNAVAILABLE_TEXT = NAV + "\nEste anuncio ya no está disponible.\nVer más anuncios"
UNAVAILABLE_EN = NAV + "\nThis content isn't available right now"
# "Vendido"/"Pendiente" SOLO en las sugerencias (otros autos): el anuncio esta activo
SOLD_ONLY_IN_SUGGESTIONS = ACTIVE
UNKNOWN = page("2018 Nissan Sentra\nPublicado hace 3 días")

CASES = [
    ("activo", ACTIVE, ITEM_URL, "active"),
    ("vendido", SOLD, ITEM_URL, "sold"),
    ("vendido (ingles)", SOLD_EN, ITEM_URL, "sold"),
    ("pendiente", PENDING, ITEM_URL, "pending"),
    ("no disponible por texto", UNAVAILABLE_TEXT, ITEM_URL, "unavailable"),
    ("no disponible por texto (ingles, apostrofe)", UNAVAILABLE_EN, ITEM_URL, "unavailable"),
    ("no disponible por URL", ACTIVE, "https://www.facebook.com/marketplace/sanluispotosi/", "unavailable"),
    ("'vendido' solo en sugerencias no cuenta", SOLD_ONLY_IN_SUGGESTIONS, ITEM_URL, "active"),
    ("desconocido (sin precio ni mensaje)", UNKNOWN, ITEM_URL, "unknown"),
]


def car(fid, city, price, first_seen, status=None, changed=None, year=2018, model="Sentra"):
    return {
        "facebook_item_id": fid, "url": f"https://www.facebook.com/marketplace/item/{fid}/",
        "title": f"{year} Nissan {model}", "price": price, "currency": "MXN",
        "search_location": city, "location": "San Luis Potosí, SLP" if city == "sanluispotosi" else "Juárez, Chih",
        "year": year, "brand": "Nissan", "model": model,
        "first_seen_at": first_seen, "status": status, "status_changed_at": changed,
    }


COSTS = {
    "ciudad_venta": "sanluispotosi", "ciudad_compra": "ciudadjuarez", "moneda": "MXN",
    "madrina": 10000, "tramites_slp": None, "reacondicionamiento": None, "colchon_porcentaje": None,
    "ganancia_minima": 15000, "anios_por_grupo": 3, "minimo_anuncios_venta": 3, "minimo_anuncios_compra": 2,
}


def main():
    results = []

    def check(name, got, expected):
        ok = got == expected
        results.append(ok)
        print(f"[{'OK' if ok else 'FALLO'}] {name}: obtenido={got!r}"
              + ("" if ok else f" esperado={expected!r}"))

    # --- classify_status
    for name, text, url, expected in CASES:
        status, reason = classify_status(text, url)
        check(f"{name} ({reason})", status, expected)

    snippet = listing_snippet(ACTIVE)
    check("snippet empieza en el titulo (sin menu)", snippet.startswith("2018 Nissan Sentra"), True)
    check("snippet sin datos del vendedor", "Juan Vendedor" in snippet, False)

    # --- velocidad de venta
    t0 = datetime(2026, 12, 1, 10, 0)
    sale = [
        car("s1", "sanluispotosi", 160000, t0, "sold", t0 + timedelta(days=4)),
        car("s2", "sanluispotosi", 170000, t0, "sold", t0 + timedelta(days=6)),
        car("s3", "sanluispotosi", 165000, t0, "unavailable", t0 + timedelta(days=11)),
        car("s4", "sanluispotosi", 168000, t0, "active", t0 + timedelta(days=1)),
        car("s5", "sanluispotosi", 175000, t0),
    ]
    v = velocity_stats(sale)
    check("velocidad: vendidos / retirados / desaparecidos",
          (v["vendidos"], v["retirados"], v["desaparecidos"]), (2, 1, 3))
    check("velocidad: mediana de dias (4, 6, 11 -> 6)", v["dias_venta"], 6)
    check("velocidad: texto", v["velocidad"], "2 vendidos · ~6 días +1 retirado")
    check("velocidad sin datos", velocity_stats([car("a", "sanluispotosi", 1, t0, "active", t0)])["velocidad"],
          "sin datos aún")
    check("velocidad solo un vendido",
          velocity_stats([car("b", "sanluispotosi", 1, t0, "sold", t0 + timedelta(hours=30))])["velocidad"],
          "1 vendido · ~1 día")

    # Por grupo: solo cuentan los anuncios de la ciudad de VENTA
    rows = sale + [car("j1", "ciudadjuarez", 120000, t0, "sold", t0 + timedelta(days=1))]
    group = build_groups(rows, COSTS)[0]
    check("grupo: velocidad solo con anuncios de SLP",
          (group["vendidos"], group["retirados"], group["dias_venta"]), (2, 1, 6))

    print(f"\nResultado: {sum(results)}/{len(results)} OK")


if __name__ == "__main__":
    main()
