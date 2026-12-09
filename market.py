"""
market.py - Reporte de MERCADO: compara precios entre la ciudad de venta
(SLP) y la ciudad de compra (Juarez) y lista prospectos de compra.

Solo LEE la base de datos (no hace scraping). Costos y metas en costos.json.
Incluye las ofertas de dealers (tabla dealer_offers, ver dealers.py).

Uso:
    python market.py            -> genera reports/mercado_*.html y lo abre
    python market.py --no-open  -> lo genera sin abrir el navegador

Las funciones de analisis son puras (se prueban sin BD en test_market.py).
"""

import argparse
import json
import os
import statistics
import webbrowser
from datetime import datetime
from pathlib import Path

from alerts import compute_alerts
from report import HTML_TEMPLATE, _json_for_script, city_label, format_datetime_es
from zones import allowed_locations_map, filter_by_zone


COSTS_FILE = "costos.json"
LOCATIONS_FILE = "locations.json"
REPORTS_DIR = "reports"

# Los rangos de anios se alinean a este anio: con 3 -> 2014-2016, 2017-2019, 2020-2022.
YEAR_ANCHOR = 2020

# Costos opcionales (null en costos.json = aun no capturado).
OPTIONAL_COSTS = ("tramites_slp", "reacondicionamiento", "colchon_porcentaje")

# Nombres cortos para encabezados de tabla (desconocidas -> nombre completo).
CITY_SHORT = {
    "sanluispotosi": "SLP",
    "ciudadjuarez": "Juárez",
}

DEALER_TAG = "Dealer · nacionalizado VU"
DEALER_NOTE = (
    "Confirma con el dealer si el VU incluye cruce y entrega en Juárez, "
    "el tipo de título y que el pedimento salga a tu nombre."
)

TOP_N = 5
TOP_NOTE = (
    "Ranking orientativo con datos de Marketplace. Con pocos días de datos la confianza "
    "es baja: confirma precios en SLP, estado mecánico y legalidad antes de comprar."
)
DEFAULT_CONFIDENCE_FACTORS = {
    "n_venta_1": 0.4,
    "n_venta_2": 0.6,
    "n_venta_3_a_5": 0.8,
    "n_venta_6_o_mas": 1.0,
    "vu_estimado": 0.85,
}

COST_LABELS = {
    "descuento_negociacion_pct": "Negociación",
    "madrina": "Madrina",
    "tramites_slp": "Trámites SLP",
    "reacondicionamiento": "Reacondicionamiento",
    "colchon_porcentaje": "Colchón (%)",
}


# ============================================================
# ANALISIS (funciones puras)
# ============================================================

def year_range(year, size):
    """(inicio, fin) del rango de 'size' anios que contiene a 'year'."""
    size = max(1, int(size))
    start = YEAR_ANCHOR + ((year - YEAR_ANCHOR) // size) * size
    return start, start + size - 1


def range_label(start, end):
    return str(start) if start == end else f"{start}–{end}"


def median(values):
    values = sorted(values)
    if not values:
        return None
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) // 2


def _key_text(text):
    return " ".join(str(text or "").split()).casefold()


# Alertas que invalidan el precio publicado: el anuncio no entra en medianas,
# grupos, prospectos ni Top 5.
EXCLUDING_ALERTS = ("bait", "filler_price")


def has_bait_alert(listing):
    """True si tiene alerta de enganche o de precio de relleno."""
    return any(a["code"] in EXCLUDING_ALERTS for a in compute_alerts(listing))


def is_usable(listing):
    """Sirve para estadisticas: precio, anio, marca y modelo, y sin alerta de
    enganche ni de precio de relleno."""
    return (
        isinstance(listing.get("price"), int)
        and listing["price"] > 0
        and isinstance(listing.get("year"), int)
        and bool(_key_text(listing.get("brand")))
        and bool(_key_text(listing.get("model")))
        and not has_bait_alert(listing)
    )


def select_market_listings(rows, costs, allowed_map):
    """Anuncios en la moneda del reporte, de las dos ciudades, dentro de su zona.

    Devuelve (conservados, descartados_por_zona).
    """
    cities = (costs["ciudad_venta"], costs["ciudad_compra"])
    currency = costs.get("moneda") or "MXN"
    candidates = [
        row for row in rows
        if row.get("currency") == currency and row.get("search_location") in cities
    ]
    return filter_by_zone(candidates, allowed_map)


def group_key(listing, size):
    start, end = year_range(listing["year"], size)
    return (_key_text(listing["brand"]), _key_text(listing["model"]), start, end)


def missing_costs(costs):
    return [name for name in OPTIONAL_COSTS if costs.get(name) is None]


def negotiation_pct(costs):
    return costs.get("descuento_negociacion_pct") or 0


def expected_sale_price(sale_median, costs):
    """Precio esperado de venta = mediana publicada x (1 - descuento de negociacion)."""
    if sale_median is None:
        return None
    return round(sale_median * (1 - negotiation_pct(costs) / 100))


def captured_costs(costs, sale_price):
    """Suma de los costos capturados (madrina incluida) para un precio de venta."""
    total = costs.get("madrina") or 0
    total += costs.get("tramites_slp") or 0
    total += costs.get("reacondicionamiento") or 0
    if costs.get("colchon_porcentaje") is not None:
        total += costs["colchon_porcentaje"] / 100 * sale_price
    return total


def confidence(n_sale, n_buy, costs):
    if n_sale >= 6 and n_buy >= 4:
        return "alta"
    if (n_sale >= costs.get("minimo_anuncios_venta", 3)
            and n_buy >= costs.get("minimo_anuncios_compra", 2)):
        return "media"
    return "baja"


def _plural(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def velocity_stats(sale_listings):
    """Velocidad de venta de un grupo en la ciudad de venta (status de track.py).

    vendidos = status 'sold'; desaparecidos = 'sold' + 'unavailable';
    dias_venta = mediana de (status_changed_at - first_seen_at) en dias de los
    desaparecidos. velocidad = texto para el reporte.
    """
    sold = [l for l in sale_listings if l.get("status") == "sold"]
    removed = [l for l in sale_listings if l.get("status") == "unavailable"]
    gone = sold + removed

    days = [
        (l["status_changed_at"] - l["first_seen_at"]).total_seconds() / 86400
        for l in gone
        if l.get("status_changed_at") is not None and l.get("first_seen_at") is not None
    ]
    sale_days = round(statistics.median(days)) if days else None

    if gone:
        text = _plural(len(sold), "vendido", "vendidos")
        if sale_days is not None:
            text += f" · ~{_plural(sale_days, 'día', 'días')}"
        if removed:
            text += f" +{_plural(len(removed), 'retirado', 'retirados')}"
    else:
        text = "sin datos aún"

    return {
        "vendidos": len(sold),
        "retirados": len(removed),
        "desaparecidos": len(gone),
        "dias_venta": sale_days,
        "velocidad": text,
    }


def build_groups(listings, costs):
    """Agrupa por (marca, modelo, rango de anios) y calcula medianas y ganancias.

    listings: anuncios ya filtrados por zona. Los no utilizables se ignoran.
    Devuelve una lista de dicts, uno por grupo.
    """
    sale_city = costs["ciudad_venta"]
    buy_city = costs["ciudad_compra"]
    size = costs.get("anios_por_grupo") or 3
    madrina = costs.get("madrina") or 0
    missing = missing_costs(costs)

    buckets = {}
    for listing in listings:
        if not is_usable(listing):
            continue
        city = listing.get("search_location")
        if city not in (sale_city, buy_city):
            continue
        key = group_key(listing, size)
        bucket = buckets.setdefault(key, {
            "brand": " ".join(str(listing["brand"]).split()),
            "model": " ".join(str(listing["model"]).split()),
            "sale": [],
            "buy": [],
            "sale_rows": [],
        })
        bucket["sale" if city == sale_city else "buy"].append(listing["price"])
        if city == sale_city:
            bucket["sale_rows"].append(listing)

    groups = []
    for (brand_key, model_key, start, end), bucket in buckets.items():
        n_sale, n_buy = len(bucket["sale"]), len(bucket["buy"])
        sale_median = median(bucket["sale"])
        sale_expected = expected_sale_price(sale_median, costs)
        buy_median = median(bucket["buy"])

        gross = net = None
        if sale_median is not None and buy_median is not None:
            gross = sale_expected - buy_median - madrina
            if not missing:
                net = round(
                    gross
                    - costs["tramites_slp"]
                    - costs["reacondicionamiento"]
                    - costs["colchon_porcentaje"] / 100 * sale_expected
                )

        groups.append({
            "key": [brand_key, model_key, start, end],
            "brand": bucket["brand"],
            "model": bucket["model"],
            "years": range_label(start, end),
            "year_start": start,
            "n_venta": n_sale,
            "n_compra": n_buy,
            "mediana_venta": sale_median,
            "precio_esperado_venta": sale_expected,
            "mediana_compra": buy_median,
            "precio_min_compra": min(bucket["buy"]) if bucket["buy"] else None,
            "precio_min_venta": min(bucket["sale"]) if bucket["sale"] else None,
            "precio_max_venta": max(bucket["sale"]) if bucket["sale"] else None,
            "confianza": confidence(n_sale, n_buy, costs),
            **velocity_stats(bucket["sale_rows"]),
            "ganancia_bruta": gross,
            "ganancia_neta": net,
        })

    return groups


def ranking_value(group):
    """Ganancia neta si existe; si no, la bruta."""
    if group["ganancia_neta"] is not None:
        return group["ganancia_neta"]
    return group["ganancia_bruta"]


def rank_groups(groups):
    """Grupos comparables (con anuncios en ambas ciudades), de mayor a menor ganancia."""
    comparable = [g for g in groups if g["ganancia_bruta"] is not None]
    return sorted(comparable, key=lambda g: (-ranking_value(g), g["brand"], g["model"]))


def only_in_sale_city(groups):
    rows = [g for g in groups if g["n_venta"] > 0 and g["n_compra"] == 0]
    return sorted(rows, key=lambda g: (-g["n_venta"], g["brand"], g["model"], g["year_start"]))


def find_prospects(listings, groups, costs):
    """Anuncios de la ciudad de compra con ganancia estimada >= ganancia_minima."""
    size = costs.get("anios_por_grupo") or 3
    min_sale = costs.get("minimo_anuncios_venta", 3)
    goal = costs.get("ganancia_minima") or 0
    complete = not missing_costs(costs)
    by_key = {tuple(g["key"]): g for g in groups}

    prospects = []
    for listing in listings:
        if listing.get("search_location") != costs["ciudad_compra"] or not is_usable(listing):
            continue
        group = by_key.get(group_key(listing, size))
        if not group or group["n_venta"] < min_sale:
            continue
        sale_price = group["precio_esperado_venta"]
        profit = round(sale_price - listing["price"] - captured_costs(costs, sale_price))
        if profit < goal:
            continue
        prospects.append({
            "source": "listing",
            "listing": listing,
            "group": group,
            "ganancia_estimada": profit,
            "costos_completos": complete,
        })

    prospects.sort(key=lambda p: -p["ganancia_estimada"])
    return prospects


def _offer_has_car(offer):
    return (
        isinstance(offer.get("year"), int)
        and bool(_key_text(offer.get("brand")))
        and bool(_key_text(offer.get("model")))
    )


def find_dealer_prospects(offers, groups, costs):
    """Ofertas de dealers. Devuelve (prospectos, pedir_cotizacion).

    - Con costo_nacional_mxn (precio MXN + VU): ganancia = mediana de venta del
      grupo - costo_nacional - costos capturados (madrina incluida). Se lista si el
      grupo tiene >= minimo_anuncios_venta y la ganancia >= ganancia_minima.
    - Sin VU pero con algun precio: va a "pedir cotizacion VU" (sin ganancia).
    - Sin ningun precio (p. ej. truncadas): no se listan.
    """
    size = costs.get("anios_por_grupo") or 3
    min_sale = costs.get("minimo_anuncios_venta", 3)
    goal = costs.get("ganancia_minima") or 0
    complete = not missing_costs(costs)
    by_key = {tuple(g["key"]): g for g in groups}

    prospects, quotes = [], []
    for offer in offers or []:
        cost = offer.get("costo_nacional_mxn")
        has_price = any(
            offer.get(k) is not None for k in ("price_usd", "price_mxn", "costo_nacional_mxn")
        )
        if not has_price:
            continue

        group = by_key.get(group_key(offer, size)) if _offer_has_car(offer) else None

        if cost is None:
            quotes.append({"offer": offer, "group": group})
            continue

        if not group or group["n_venta"] < min_sale:
            continue
        sale_price = group["precio_esperado_venta"]
        profit = round(sale_price - cost - captured_costs(costs, sale_price))
        if profit < goal:
            continue
        prospects.append({
            "source": "dealer",
            "offer": offer,
            "group": group,
            "ganancia_estimada": profit,
            "costos_completos": complete,
        })

    prospects.sort(key=lambda p: -p["ganancia_estimada"])
    quotes.sort(key=lambda q: (q["group"] is None, q["offer"].get("price_mxn") or 0))
    return prospects, quotes


def landed_cost_in_sale_city(cost, costs, sale_median=None):
    """Costo puesto en la ciudad de venta = costo nacional + costos capturados.

    El colchon (%) se calcula sobre la mediana de venta; sin mediana no se suma.
    Devuelve (costo_puesto, colchon_incluido).
    """
    total = cost + (costs.get("madrina") or 0)
    total += costs.get("tramites_slp") or 0
    total += costs.get("reacondicionamiento") or 0
    cushion = costs.get("colchon_porcentaje")
    if cushion is not None and sale_median is not None:
        total += cushion / 100 * sale_median
        return round(total), True
    return round(total), cushion is None


def find_dealer_without_reference(offers, groups, costs):
    """Ofertas con costo_nacional_mxn cuyo grupo NO llega a minimo_anuncios_venta
    en la ciudad de venta. Ordenadas por costo puesto en esa ciudad (ascendente)."""
    size = costs.get("anios_por_grupo") or 3
    min_sale = costs.get("minimo_anuncios_venta", 3)
    by_key = {tuple(g["key"]): g for g in groups}

    rows = []
    for offer in offers or []:
        cost = offer.get("costo_nacional_mxn")
        if cost is None:
            continue
        group = by_key.get(group_key(offer, size)) if _offer_has_car(offer) else None
        n_sale = group["n_venta"] if group else 0
        if n_sale >= min_sale:
            continue
        sale_median = group["mediana_venta"] if group else None
        landed, cushion_ok = landed_cost_in_sale_city(
            cost, costs, expected_sale_price(sale_median, costs)
        )
        rows.append({
            "offer": offer,
            "group": group,
            "n_venta": n_sale,
            "mediana_venta": sale_median,
            "costo_puesto": landed,
            "colchon_incluido": cushion_ok,
        })

    rows.sort(key=lambda r: r["costo_puesto"])
    return rows


def observed_span(listings):
    """(primer first_seen, ultimo first_seen, dias calendario observados)."""
    dates = [l["first_seen_at"] for l in listings if l.get("first_seen_at") is not None]
    if not dates:
        return None, None, 0
    first, last = min(dates), max(dates)
    return first, last, (last.date() - first.date()).days + 1


def confidence_factor(n_sale, costs, vu_estimated=False):
    """Factor 0-1 segun anuncios de referencia en la ciudad de venta (costos.json)."""
    factors = dict(DEFAULT_CONFIDENCE_FACTORS, **(costs.get("factores_confianza") or {}))
    if n_sale <= 0:
        return 0.0
    if n_sale == 1:
        factor = factors["n_venta_1"]
    elif n_sale == 2:
        factor = factors["n_venta_2"]
    elif n_sale <= 5:
        factor = factors["n_venta_3_a_5"]
    else:
        factor = factors["n_venta_6_o_mas"]
    if vu_estimated:
        factor *= factors["vu_estimado"]
    return factor


def confidence_text(factor):
    if factor >= 0.9:
        return "alta"
    if factor >= 0.6:
        return "media"
    return "baja"


def estimated_vu(offers):
    """Mediana de los VU publicados (todas las ofertas), o None si no hay."""
    return median([o["vu_nacional_mxn"] for o in offers or []
                   if isinstance(o.get("vu_nacional_mxn"), int)])


def rank_investments(listings, offers, groups, costs):
    """Candidatos para invertir, de mayor a menor puntaje.

    a) anuncios utilizables de la ciudad de compra (ya filtrados por zona, sin bait);
    b) ofertas de dealer con costo_nacional_mxn;
    c) ofertas de dealer con price_mxn sin VU -> VU estimado (mediana de VU publicados).
    Solo cuentan si el grupo tiene >= 1 anuncio en la ciudad de venta, la ganancia
    es > 0 y (si hay presupuesto_max) el costo puesto no lo supera.
    """
    size = costs.get("anios_por_grupo") or 3
    budget = costs.get("presupuesto_max")
    madrina = costs.get("madrina") or 0
    missing = missing_costs(costs)
    by_key = {tuple(g["key"]): g for g in groups}
    vu_guess = estimated_vu(offers)

    raw = []
    for listing in listings:
        if listing.get("search_location") == costs["ciudad_compra"] and is_usable(listing):
            raw.append(("listing", listing, listing["price"], None, False))
    for offer in offers or []:
        if not _offer_has_car(offer):
            continue
        if offer.get("costo_nacional_mxn") is not None:
            raw.append(("dealer", offer, offer["price_mxn"], offer["vu_nacional_mxn"], False))
        elif isinstance(offer.get("price_mxn"), int) and vu_guess is not None:
            raw.append(("dealer", offer, offer["price_mxn"], vu_guess, True))

    candidates = []
    for source, item, purchase, vu, vu_estimated in raw:
        group = by_key.get(group_key(item, size))
        if not group or group["n_venta"] == 0:
            continue
        sale_price = group["precio_esperado_venta"]
        buy_cost = purchase + (vu or 0)
        other_costs = captured_costs(costs, sale_price) - madrina
        landed = round(buy_cost + madrina + other_costs)
        profit = sale_price - landed
        if profit <= 0 or (budget is not None and landed > budget):
            continue
        factor = confidence_factor(group["n_venta"], costs, vu_estimated)
        candidates.append({
            "source": source,
            "item": item,
            "group": group,
            "compra": purchase,
            "vu": vu,
            "vu_estimado": vu_estimated,
            "madrina": madrina,
            "otros_costos": round(other_costs),
            "costo_compra": buy_cost,
            "costo_puesto": landed,
            "ganancia": profit,
            "retorno_pct": profit / landed * 100,
            "confianza": factor,
            "confianza_texto": confidence_text(factor),
            "puntaje": profit * factor,
            "faltan_costos": list(missing),
        })

    candidates.sort(key=lambda c: (-c["puntaje"], -c["ganancia"], c["costo_puesto"]))
    return candidates


def analyze(rows, costs, allowed_map, dealer_offers=None):
    """Analisis completo. Devuelve un dict con todo lo que usan la consola y el HTML.

    dealer_offers: filas de dealer_offers (opcional); se suman a los prospectos.
    """
    listings, discarded = select_market_listings(rows, costs, allowed_map)
    groups = build_groups(listings, costs)
    first, last, days = observed_span(listings)

    per_city = {}
    for city in (costs["ciudad_venta"], costs["ciudad_compra"]):
        city_rows = [l for l in listings if l.get("search_location") == city]
        per_city[city] = {
            "total": len(city_rows),
            "usable": sum(1 for l in city_rows if is_usable(l)),
            "zone_discarded": len(discarded.get(city, [])),
        }

    dealer_prospects, dealer_quotes = find_dealer_prospects(dealer_offers, groups, costs)
    prospects = find_prospects(listings, groups, costs) + dealer_prospects
    prospects.sort(key=lambda p: -p["ganancia_estimada"])

    return {
        "listings": listings,
        "groups": groups,
        "ranking": rank_groups(groups),
        "only_sale": only_in_sale_city(groups),
        "prospects": prospects,
        "dealer_quotes": dealer_quotes,
        "dealer_no_reference": find_dealer_without_reference(dealer_offers, groups, costs),
        "top": rank_investments(listings, dealer_offers, groups, costs)[:TOP_N],
        "per_city": per_city,
        "first_seen": first,
        "last_seen": last,
        "days": days,
        "missing_costs": missing_costs(costs),
    }


# ============================================================
# SALIDA
# ============================================================

def money(amount, currency="MXN"):
    if amount is None:
        return "—"
    return f"${round(amount):,} {currency}"


def print_console(result, costs, limit_models=10, limit_prospects=5):
    currency = costs.get("moneda") or "MXN"
    sale = city_label(costs["ciudad_venta"])
    buy = city_label(costs["ciudad_compra"])

    for city, info in result["per_city"].items():
        print(f"{city_label(city)}: {info['total']} anuncios "
              f"({info['usable']} utilizables, {info['zone_discarded']} fuera de zona)")
    print(f"Días observados: {result['days']}  ·  Grupos comparables: {len(result['ranking'])}")
    if result["missing_costs"]:
        print("Costos FALTANTES: " + ", ".join(COST_LABELS[c] for c in result["missing_costs"])
              + " (ganancia neta = no disponible)")

    print(f"\nTOP {TOP_N} PARA INVERTIR:")
    if not result.get("top"):
        print("  (sin candidatos con referencia en " + sale + " y ganancia > 0)")
    for i, c in enumerate(result.get("top") or [], start=1):
        item, g = c["item"], c["group"]
        origin = (f"Marketplace · {buy}" if c["source"] == "listing"
                  else f"Dealer · {item.get('dealer_name')}")
        vu = ""
        if c["vu"] is not None:
            vu = f" + VU{' est.' if c['vu_estimado'] else ''} {money(c['vu'], currency)}"
        print(f"  #{i} {money(c['ganancia'], currency)} ({c['retorno_pct']:.0f}%) · "
              f"puntaje {money(c['puntaje'], currency)} · {item.get('title')} · {origin} · "
              f"compra {money(c['compra'], currency)}{vu} → puesto {money(c['costo_puesto'], currency)} · "
              f"vende ~{money(g['precio_esperado_venta'], currency)} "
              f"(mediana {money(g['mediana_venta'], currency)} -{negotiation_pct(costs)}%, {g['n_venta']} anuncios) · "
              f"confianza {c['confianza_texto']} ({c['confianza']:.2f})")

    print(f"\nTop {limit_models} modelos (venta {sale} / compra {buy}):")
    if not result["ranking"]:
        print("  (sin grupos comparables)")
    for i, g in enumerate(result["ranking"][:limit_models], start=1):
        net = money(g["ganancia_neta"], currency) if g["ganancia_neta"] is not None else "—"
        print(f"  {i:>2}. {g['brand']} {g['model']} {g['years']}: "
              f"{g['n_venta']}/{g['n_compra']} anuncios, "
              f"mediana {money(g['mediana_venta'], currency)} vs {money(g['mediana_compra'], currency)}, "
              f"bruta {money(g['ganancia_bruta'], currency)}, neta {net}, confianza {g['confianza']}")

    print(f"\nTop {limit_prospects} prospectos en {buy} "
          f"(ganancia mínima {money(costs.get('ganancia_minima'), currency)}):")
    if not result["prospects"]:
        print("  (ninguno)")
    for i, p in enumerate(result["prospects"][:limit_prospects], start=1):
        note = "" if p["costos_completos"] else " (solo costos capturados)"
        if p["source"] == "dealer":
            o = p["offer"]
            print(f"  {i}. {money(p['ganancia_estimada'], currency)}{note} · {DEALER_TAG} · "
                  f"{o.get('title')} #{o.get('stock_number')} · costo {money(o['costo_nacional_mxn'], currency)} · "
                  f"{o.get('dealer_name')}")
        else:
            l = p["listing"]
            print(f"  {i}. {money(p['ganancia_estimada'], currency)}{note} · "
                  f"{l.get('title')} · {money(l['price'], currency)} · {l.get('location')} · {l.get('url')}")

    quotes = result.get("dealer_quotes") or []
    print(f"\nOfertas de dealers para pedir cotización VU: {len(quotes)}")
    for q in quotes[:limit_prospects]:
        o = q["offer"]
        ref = f" · mediana {sale} {money(q['group']['mediana_venta'], currency)}" if q["group"] else ""
        print(f"  - {o.get('title')} #{o.get('stock_number')} · "
              f"{money(o.get('price_usd'), 'USD')} / {money(o.get('price_mxn'), currency)}{ref} · "
              f"{o.get('dealer_name')}")

    weak = result.get("dealer_no_reference") or []
    print(f"\nOfertas de dealer sin referencia en {sale}: {len(weak)}")
    for r in weak:
        o = r["offer"]
        ref = (f"mediana {money(r['mediana_venta'], currency)} (referencia débil)"
               if r["mediana_venta"] is not None else "sin mediana")
        print(f"  - {o.get('title')} ({o.get('year') or '—'}) · "
              f"costo nacional {money(o['costo_nacional_mxn'], currency)} "
              f"({money(o.get('price_mxn'), currency)} + VU {money(o.get('vu_nacional_mxn'), currency)}) · "
              f"puesto en {sale} {money(r['costo_puesto'], currency)} · "
              f"{r['n_venta']} anuncios en {sale}, {ref}")


def _group_payload(g):
    return {k: v for k, v in g.items() if k != "key"}


def _top_payload(c, costs):
    currency = costs.get("moneda") or "MXN"
    item, g = c["item"], c["group"]
    buy = city_label(costs["ciudad_compra"])
    breakdown = [["Compra", c["compra"]]]
    if c["vu"] is not None:
        breakdown.append(["VU estimado" if c["vu_estimado"] else "VU", c["vu"]])
    breakdown.append(["Madrina", c["madrina"]])
    if c["otros_costos"]:
        breakdown.append(["Costos", c["otros_costos"]])

    warnings = []
    if c["source"] == "listing":
        warnings.append(["warning", "Verificar legalidad (nacional vs fronterizo)"])
    if c["vu_estimado"]:
        warnings.append(["warning", "VU estimado: pide cotización"])
    if c["faltan_costos"]:
        warnings.append(["danger", "Faltan costos: "
                         + ", ".join(COST_LABELS[k] for k in c["faltan_costos"])])
    if g.get("desaparecidos"):
        warnings.append(["good", "Velocidad de venta: " + g["velocidad"]])
    else:
        warnings.append(["info", "Velocidad de venta: pendiente"])

    is_listing = c["source"] == "listing"
    return {
        "title": item.get("title"),
        "year": item.get("year"),
        "origin": f"Marketplace · {buy}" if is_listing else f"Dealer · {item.get('dealer_name') or ''}".strip(),
        "image": item.get("image_url") if is_listing else None,
        "url": item.get("url") if is_listing else item.get("dealer_url"),
        "ganancia": c["ganancia"],
        "retorno_pct": round(c["retorno_pct"], 1),
        "mediana_venta": g["mediana_venta"],
        "precio_esperado": g["precio_esperado_venta"],
        "n_venta": g["n_venta"],
        "min_venta": g["precio_min_venta"],
        "max_venta": g["precio_max_venta"],
        "breakdown": breakdown,
        "costo_puesto": c["costo_puesto"],
        "confianza": round(c["confianza"], 2),
        "confianza_texto": c["confianza_texto"],
        "warnings": warnings,
        "currency": currency,
    }


def build_payload(result, costs, generated_at):
    currency = costs.get("moneda") or "MXN"
    costs_used = [{"label": COST_LABELS["descuento_negociacion_pct"],
                   "value": f"{negotiation_pct(costs)}%"}]
    for name in ("madrina",) + OPTIONAL_COSTS:
        value = costs.get(name)
        if value is not None:
            text = f"{value}%" if name == "colchon_porcentaje" else money(value, currency)
            costs_used.append({"label": COST_LABELS[name], "value": text})

    def group_label(g):
        return f"{g['brand']} {g['model']} {g['years']}"

    prospects = []
    for p in result["prospects"]:
        g = p["group"]
        if p["source"] == "dealer":
            o = p["offer"]
            parts = [DEALER_TAG, o.get("dealer_name"), o.get("location"),
                     f"#{o.get('stock_number')}" if o.get("stock_number") else None,
                     "Grupo: " + group_label(g)]
            item = {
                "title": o.get("title"),
                "price": o.get("costo_nacional_mxn"),
                "price_note": (f"{money(o.get('price_mxn'), currency)} + VU "
                               f"{money(o.get('vu_nacional_mxn'), currency)}"),
                "url": o.get("dealer_url"),
                "image": None,
            }
        else:
            l = p["listing"]
            mileage = l.get("mileage")
            parts = [l.get("location"),
                     f"{mileage:,} mi" if isinstance(mileage, int) else None,
                     "Grupo: " + group_label(g)]
            item = {
                "title": l.get("title"),
                "price": l.get("price"),
                "price_note": None,
                "url": l.get("url"),
                "image": l.get("image_url"),
            }
        item.update({
            "source": p["source"],
            "l2": [x for x in parts if x],
            "n_venta": g["n_venta"],
            "mediana_venta": g["mediana_venta"],
            "precio_esperado": g["precio_esperado_venta"],
            "confianza": g["confianza"],
            "ganancia": p["ganancia_estimada"],
            "completa": p["costos_completos"],
        })
        prospects.append(item)

    quotes = []
    for q in result.get("dealer_quotes") or []:
        o, g = q["offer"], q["group"]
        parts = [o.get("dealer_name"), o.get("location"),
                 f"#{o.get('stock_number')}" if o.get("stock_number") else None,
                 "Grupo: " + group_label(g) if g else "Sin datos de venta en " + city_label(costs["ciudad_venta"])]
        quotes.append({
            "title": o.get("title"),
            "price_usd": o.get("price_usd"),
            "price_mxn": o.get("price_mxn"),
            "url": o.get("dealer_url"),
            "l2": [x for x in parts if x],
            "mediana_venta": g["mediana_venta"] if g else None,
            "n_venta": g["n_venta"] if g else 0,
        })

    return {
        "meta": {
            "currency": currency,
            "sale_city": city_label(costs["ciudad_venta"]),
            "buy_city": city_label(costs["ciudad_compra"]),
            "sale_short": CITY_SHORT.get(costs["ciudad_venta"], city_label(costs["ciudad_venta"])),
            "buy_short": CITY_SHORT.get(costs["ciudad_compra"], city_label(costs["ciudad_compra"])),
            "per_city": [
                {"city": city_label(c), **info} for c, info in result["per_city"].items()
            ],
            "days": result["days"],
            "first_seen": format_datetime_es(result["first_seen"]),
            "last_seen": format_datetime_es(result["last_seen"]),
            "comparable": len(result["ranking"]),
            "costs_used": costs_used,
            "costs_missing": [COST_LABELS[c] for c in result["missing_costs"]],
            "goal": costs.get("ganancia_minima"),
            "min_sale": costs.get("minimo_anuncios_venta"),
            "dealer_note": DEALER_NOTE,
            "top_note": TOP_NOTE,
            "negotiation_pct": negotiation_pct(costs),
            "top_n": TOP_N,
            "generated_at": generated_at,
        },
        "ranking": [_group_payload(g) for g in result["ranking"]],
        "only_sale": [_group_payload(g) for g in result["only_sale"]],
        "prospects": prospects,
        "dealer_quotes": quotes,
        "top": [_top_payload(c, costs) for c in result.get("top") or []],
        "dealer_no_reference": [
            {
                "title": r["offer"].get("title"),
                "year": r["offer"].get("year"),
                "costo_nacional": r["offer"].get("costo_nacional_mxn"),
                "price_mxn": r["offer"].get("price_mxn"),
                "vu": r["offer"].get("vu_nacional_mxn"),
                "costo_puesto": r["costo_puesto"],
                "colchon_incluido": r["colchon_incluido"],
                "n_venta": r["n_venta"],
                "mediana_venta": r["mediana_venta"],
                "url": r["offer"].get("dealer_url"),
            }
            for r in result.get("dealer_no_reference") or []
        ],
    }


def _base_css():
    """Reutiliza el CSS del reporte de anuncios (report.py)."""
    start = HTML_TEMPLATE.index("<style>") + len("<style>")
    return HTML_TEMPLATE[start:HTML_TEMPLATE.index("</style>")]


def build_html(payload):
    return (
        MARKET_TEMPLATE
        .replace("__BASE_CSS__", _base_css())
        .replace("__PAYLOAD__", _json_for_script(payload))
    )


def write_market_report(result, costs, open_browser=True):
    now = datetime.now()
    payload = build_payload(result, costs, format_datetime_es(now))
    os.makedirs(REPORTS_DIR, exist_ok=True)
    path = Path(REPORTS_DIR) / f"mercado_{now:%Y%m%d_%H%M%S}.html"
    path.write_text(build_html(payload), encoding="utf-8")
    if open_browser:
        webbrowser.open(path.resolve().as_uri())
    return str(path)


def load_json(path):
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def main():
    parser = argparse.ArgumentParser(description="Reporte de mercado (solo lee la BD).")
    parser.add_argument("--no-open", action="store_true", help="No abrir el navegador.")
    args = parser.parse_args()

    costs = load_json(COSTS_FILE)
    allowed_map = allowed_locations_map(load_json(LOCATIONS_FILE))

    from database import fetch_all_listings, fetch_dealer_offers, fetch_listing_statuses
    rows = fetch_all_listings()
    statuses = fetch_listing_statuses()   # {} si aun no hay seguimiento (track.py)
    for row in rows:
        row.update(statuses.get(row.get("facebook_item_id"), {}))
    try:
        dealer_offers = fetch_dealer_offers()
    except Exception as exc:
        # La tabla aun no existe si nunca se ha ejecutado dealers.py
        print(f"(Sin ofertas de dealers: {type(exc).__name__})")
        dealer_offers = []

    result = analyze(rows, costs, allowed_map, dealer_offers)
    print_console(result, costs)

    path = write_market_report(result, costs, open_browser=not args.no_open)
    print(f"\nReporte de mercado: {path}")


MARKET_TEMPLATE = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CarHunter · Mercado</title>
<style>
__BASE_CSS__
/* ---------- Mercado ---------- */
section{margin-top:30px}
h2{font-size:20px;letter-spacing:-.01em;margin:0 0 6px 6px}
.hint{color:var(--muted);font-size:13px;margin:0 0 14px 6px}
.costs{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.cost{font-size:12.5px;font-weight:650;padding:5px 11px;border-radius:999px;
  background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14);color:var(--muted)}
.cost.missing{color:var(--warning);background:rgba(255,200,80,.14);border-color:rgba(255,211,107,.45)}
.tablewrap{--radius:22px;padding:6px;overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{padding:10px 12px;text-align:right;white-space:nowrap}
th{white-space:normal;vertical-align:bottom}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
th{color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;font-weight:700;
  cursor:pointer;user-select:none;border-bottom:1px solid rgba(255,255,255,.14)}
th:hover{color:var(--text)}
th.on::after{content:" ▾"}
th.on.asc::after{content:" ▴"}
td{border-bottom:1px solid rgba(255,255,255,.06)}
tr:last-child td{border-bottom:0}
tbody tr:hover td{background:rgba(255,255,255,.05)}
tr.low td{color:var(--faint)}
td.pos{color:var(--good);font-weight:700}
td.neg{color:var(--danger);font-weight:700}
tr.low td.pos,tr.low td.neg{color:var(--faint)}
td.pending{color:var(--faint);font-style:italic}
.conf{font-size:11.5px;font-weight:700;padding:3px 9px;border-radius:999px;border:1px solid transparent}
.conf.alta{color:var(--good);background:rgba(80,240,170,.11);border-color:rgba(111,242,180,.26)}
.conf.media{color:var(--warning);background:rgba(255,200,80,.12);border-color:rgba(255,211,107,.28)}
.conf.baja{color:var(--faint);background:rgba(255,255,255,.05);border-color:rgba(255,255,255,.1)}
.profit{display:flex;flex-direction:column;align-items:flex-end;gap:2px;margin-right:8px}
.profit .v{font-size:22px;font-weight:800;color:var(--good);white-space:nowrap}
.profit .k{font-size:11.5px;color:var(--muted);white-space:nowrap}
.act{display:flex;align-items:center;gap:14px}
.ref{font-size:13px;color:var(--muted)}
.ref b{color:var(--text);font-weight:650}
.top .pos{font-size:26px;font-weight:800;letter-spacing:-.03em;color:var(--accent);margin-right:4px}
.l4{font-size:12.5px;color:var(--muted)}
.l4 b{color:var(--text);font-weight:650}
.confrow{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--muted)}
.bar{width:120px;height:6px;border-radius:999px;background:rgba(255,255,255,.10);overflow:hidden}
.bar i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#8fd0ff,#6ff2b4)}
.top .profit .r{font-size:13px;font-weight:700;color:var(--text)}
#top + .note{margin-top:12px}
.tag{font-size:11px;font-weight:800;letter-spacing:.04em;padding:3px 9px;border-radius:999px;margin-right:6px;
  color:#1a1030;background:linear-gradient(145deg,#ffe9a8,#ffd36b)}
.pnote{font-size:12.5px;color:var(--muted);white-space:nowrap}
.note{--radius:16px;padding:12px 16px;margin:0 0 14px;font-size:13px;color:var(--warning)}
@media (max-width:640px){
  .act{justify-content:space-between}
  .profit{align-items:flex-start}
  .top .apill{white-space:normal}
  .top .act{flex-wrap:wrap}
  .top .act a.btn{width:auto;flex:1 1 auto}
}
</style>
</head>
<body>
<div class="bg"><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div></div>

<div class="wrap">
  <header class="hero glass">
    <div class="brand" style="flex-direction:column;align-items:flex-start">
      <h1>CarHunter · Mercado</h1>
      <div class="sub" id="sub"></div>
      <div class="costs" id="costs"></div>
    </div>
    <div class="stats" id="stats"></div>
  </header>

  <section>
    <h2 id="top-title">Top para invertir</h2>
    <div class="list" id="top"></div>
    <p class="note glass" id="top-note"></p>
  </section>

  <section>
    <h2>Ranking de modelos</h2>
    <p class="hint" id="rank-hint"></p>
    <div class="glass tablewrap"><table id="rank"></table></div>
  </section>

  <section>
    <h2 id="pros-title">Prospectos</h2>
    <p class="hint" id="pros-hint"></p>
    <div class="list" id="pros"></div>
  </section>

  <section>
    <h2>Pedir cotización VU</h2>
    <p class="hint" id="quotes-hint"></p>
    <p class="note glass" id="quotes-note"></p>
    <div class="list" id="quotes"></div>
  </section>

  <section>
    <h2 id="weak-title">Ofertas de dealer sin referencia</h2>
    <p class="hint" id="weak-hint"></p>
    <div class="glass tablewrap"><table id="weak"></table></div>
  </section>

  <section>
    <h2 id="only-title">Solo en venta</h2>
    <p class="hint" id="only-hint"></p>
    <div class="glass tablewrap"><table id="only"></table></div>
  </section>

  <footer id="footer"></footer>
</div>

<script type="application/json" id="payload">__PAYLOAD__</script>
<script>
(function(){
  "use strict";
  var P = JSON.parse(document.getElementById("payload").textContent);
  var M = P.meta || {}, CUR = M.currency || "MXN";
  var CAR_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 16l1.5-5.2A2 2 0 0 1 8.4 9.4h7.2a2 2 0 0 1 1.9 1.4L19 16"/><rect x="3" y="16" width="18" height="4" rx="1.5"/></svg>';

  function money(n){ return typeof n === "number" ? "$" + Math.round(n).toLocaleString("en-US") + " " + CUR : "—"; }
  function el(tag, cls, text){
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function byId(id){ return document.getElementById(id); }

  // ---------- Encabezado ----------
  var sub = ["Venta: " + M.sale_city, "Compra: " + M.buy_city];
  if (M.first_seen) sub.push(M.days + (M.days === 1 ? " día" : " días") + " de datos (" + M.first_seen + " – " + M.last_seen + ")");
  byId("sub").textContent = sub.join("  ·  ");

  var costs = byId("costs");
  (M.costs_used || []).forEach(function(c){ costs.appendChild(el("span", "cost", c.label + ": " + c.value)); });
  (M.costs_missing || []).forEach(function(c){ costs.appendChild(el("span", "cost missing", "FALTA: " + c)); });

  var stats = (M.per_city || []).map(function(c){ return ["", c.total, "Anuncios " + c.city]; });
  stats.push(["new", M.comparable, "Grupos comparables"]);
  stats.push(["warn", (P.prospects || []).length, "Prospectos"]);
  stats.forEach(function(s){
    var box = el("div", "stat glass " + s[0]);
    box.appendChild(el("div", "v", s[1]));
    box.appendChild(el("div", "l", s[2]));
    byId("stats").appendChild(box);
  });

  // ---------- Top para invertir ----------
  function placeholderTop(){ var ph = el("div", "ph"); ph.innerHTML = CAR_SVG; return ph; }
  byId("top-title").textContent = "Top " + (M.top_n || 5) + " para invertir";
  byId("top-note").textContent = M.top_note || "";
  var topBox = byId("top");
  if (!(P.top || []).length){
    topBox.appendChild(el("div", "empty glass",
      "Sin candidatos: ningún carro comprable tiene referencia en " + M.sale_city + " con ganancia positiva."));
  }
  (P.top || []).forEach(function(c, idx){
    var r = el("article", "row glass top");
    var thumb = el("div", "thumb");
    if (typeof c.image === "string" && c.image.indexOf("https://") === 0){
      var img = document.createElement("img");
      img.loading = "lazy"; img.referrerPolicy = "no-referrer";
      img.alt = c.title || "Vehículo"; img.src = c.image;
      img.addEventListener("error", function(){ img.replaceWith(placeholderTop()); });
      thumb.appendChild(img);
    } else thumb.appendChild(placeholderTop());
    r.appendChild(thumb);

    var data = el("div", "data");
    var l1 = el("div", "l1");
    l1.appendChild(el("div", "pos", "#" + (idx + 1)));
    var t = el("div", "title", (c.title || "Sin título") + (c.year && String(c.title || "").indexOf(String(c.year)) < 0 ? " · " + c.year : ""));
    t.title = c.title || "";
    l1.appendChild(t);
    data.appendChild(l1);

    var l2 = el("div", "l2");
    if (String(c.origin).indexOf("Dealer") === 0) l2.appendChild(el("span", "tag", "DEALER"));
    l2.appendChild(document.createTextNode(c.origin));
    data.appendChild(l2);

    var sells = el("div", "l4");
    sells.appendChild(document.createTextNode("Se vende en " + M.sale_short + ": mediana publicada " + money(c.mediana_venta) + " → precio esperado ~"));
    sells.appendChild(el("b", "", money(c.precio_esperado)));
    var range = (typeof c.min_venta === "number" && typeof c.max_venta === "number")
      ? ", rango " + money(c.min_venta) + "–" + money(c.max_venta) : "";
    sells.appendChild(document.createTextNode(" con " + M.negotiation_pct + "% de negociación (" + c.n_venta +
      (c.n_venta === 1 ? " anuncio" : " anuncios") + range + ")"));
    data.appendChild(sells);

    var bd = el("div", "l4");
    (c.breakdown || []).forEach(function(b, i){
      if (i) bd.appendChild(document.createTextNode(" + "));
      bd.appendChild(document.createTextNode(b[0] + " " + money(b[1])));
    });
    bd.appendChild(document.createTextNode(" = "));
    bd.appendChild(el("b", "", money(c.costo_puesto) + " puesto"));
    data.appendChild(bd);

    var cr = el("div", "confrow");
    cr.appendChild(document.createTextNode("Confianza " + c.confianza_texto));
    var bar = el("div", "bar"), fill = el("i");
    fill.style.width = Math.max(0, Math.min(100, Math.round((c.confianza || 0) * 100))) + "%";
    bar.appendChild(fill);
    cr.appendChild(bar);
    cr.appendChild(document.createTextNode(Math.round((c.confianza || 0) * 100) + "%"));
    data.appendChild(cr);

    var l3 = el("div", "l3");
    (c.warnings || []).forEach(function(w){
      var pill = el("span", "apill " + w[0]);
      pill.appendChild(el("i", "dot"));
      pill.appendChild(el("span", "", w[1]));
      l3.appendChild(pill);
    });
    data.appendChild(l3);
    r.appendChild(data);

    var act = el("div", "act");
    var prof = el("div", "profit");
    prof.appendChild(el("div", "v", money(c.ganancia)));
    prof.appendChild(el("div", "r", "retorno " + c.retorno_pct + "%"));
    prof.appendChild(el("div", "k", "ganancia estimada"));
    act.appendChild(prof);
    if (typeof c.url === "string" && c.url.indexOf("https://www.facebook.com/") === 0){
      var a = el("a", "btn", "Ver ↗");
      a.href = c.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      act.appendChild(a);
    }
    r.appendChild(act);
    topBox.appendChild(r);
  });

  // ---------- Tablas ordenables ----------
  function sortableTable(table, cols, rows, sortKey, desc, rowClass){
    var state = { key: sortKey, desc: desc };
    var thead = el("thead"), tbody = el("tbody"), hr = el("tr");
    cols.forEach(function(c){
      var th = el("th", "", c.label);
      if (c.sort !== false){
        th.addEventListener("click", function(){
          if (state.key === c.key) state.desc = !state.desc;
          else { state.key = c.key; state.desc = c.num !== false; }
          draw();
        });
      }
      th.dataset.key = c.key;
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead); table.appendChild(tbody);

    function value(r, key){
      var col = cols.filter(function(c){ return c.key === key; })[0];
      return col && col.value ? col.value(r) : r[key];
    }
    function draw(){
      Array.prototype.forEach.call(hr.children, function(th){
        th.classList.toggle("on", th.dataset.key === state.key);
        th.classList.toggle("asc", th.dataset.key === state.key && !state.desc);
      });
      var sorted = rows.slice().sort(function(a, b){
        var x = value(a, state.key), y = value(b, state.key);
        if (x === null || x === undefined) return 1;
        if (y === null || y === undefined) return -1;
        var r = typeof x === "number" ? x - y : String(x).localeCompare(String(y), "es");
        return state.desc ? -r : r;
      });
      tbody.replaceChildren();
      if (!sorted.length){
        var tr0 = el("tr"), td0 = el("td", "", "Sin datos todavía.");
        td0.colSpan = cols.length; td0.style.textAlign = "center"; td0.style.color = "var(--muted)";
        tr0.appendChild(td0); tbody.appendChild(tr0);
        return;
      }
      sorted.forEach(function(r){
        var tr = el("tr", rowClass ? rowClass(r) : "");
        cols.forEach(function(c){
          var td = el("td", c.cls ? c.cls(r) : "");
          var content = c.render ? c.render(r) : r[c.key];
          if (content instanceof Node) td.appendChild(content);
          else td.textContent = content === null || content === undefined ? "—" : String(content);
          tr.appendChild(td);
        });
        tbody.appendChild(tr);
      });
    }
    draw();
  }

  function signCls(key){ return function(r){ return typeof r[key] === "number" ? (r[key] >= 0 ? "pos" : "neg") : ""; }; }
  function modelName(r){ return r.brand + " " + r.model; }
  function confPill(r){ return el("span", "conf " + r.confianza, r.confianza); }
  var CONF_ORDER = { alta: 3, media: 2, baja: 1 };

  var hasNet = (P.ranking || []).some(function(r){ return typeof r.ganancia_neta === "number"; });
  sortableTable(byId("rank"), [
    { key: "modelo", label: "Modelo", num: false, value: modelName, render: modelName },
    { key: "year_start", label: "Años", render: function(r){ return r.years; } },
    { key: "n_venta", label: "Anuncios " + M.sale_short },
    { key: "n_compra", label: "Anuncios " + M.buy_short },
    { key: "mediana_venta", label: "Mediana " + M.sale_short, render: function(r){ return money(r.mediana_venta); } },
    { key: "mediana_compra", label: "Mediana " + M.buy_short, render: function(r){ return money(r.mediana_compra); } },
    { key: "ganancia_bruta", label: "Ganancia bruta", cls: signCls("ganancia_bruta"), render: function(r){ return money(r.ganancia_bruta); } },
    { key: "ganancia_neta", label: "Ganancia neta", cls: signCls("ganancia_neta"), render: function(r){ return typeof r.ganancia_neta === "number" ? money(r.ganancia_neta) : "faltan costos"; } },
    { key: "confianza", label: "Confianza", value: function(r){ return CONF_ORDER[r.confianza] || 0; }, render: confPill },
    { key: "dias_venta", label: "Velocidad de venta", cls: function(r){ return r.desaparecidos ? "" : "pending"; }, render: function(r){ return r.velocidad || "sin datos aún"; } }
  ], P.ranking || [], hasNet ? "ganancia_neta" : "ganancia_bruta", true,
     function(r){ return r.confianza === "baja" ? "low" : ""; });
  byId("rank-hint").textContent = "Grupos con anuncios en ambas ciudades (marca, modelo y rango de años). " +
    "Bruta = mediana " + M.sale_city + " × (1 − " + M.negotiation_pct + "% de negociación) − mediana " + M.buy_city +
    " − madrina. Las medianas de la tabla son las publicadas. Clic en una columna para ordenar. Confianza baja en gris.";

  // ---------- Prospectos ----------
  byId("pros-title").textContent = "Prospectos en " + M.buy_city;
  byId("pros-hint").textContent = "Ganancia estimada = precio esperado en " + M.sale_city + " (mediana − " + M.negotiation_pct + "%) − precio − costos" +
    (M.costs_missing && M.costs_missing.length ? " capturados (faltan: " + M.costs_missing.join(", ") + ")" : "") +
    ". Mínimo " + money(M.goal) + "; grupos con al menos " + M.min_sale + " anuncios en " + M.sale_city + "." +
    " Dealers: el precio mostrado es el costo nacionalizado (precio MXN + VU). " + M.dealer_note;

  // ---------- Pedir cotizacion VU (dealers sin VU) ----------
  byId("quotes-hint").textContent = "Ofertas de dealers con precio pero sin VU publicado: no se calcula ganancia.";
  byId("quotes-note").textContent = M.dealer_note;
  var quotesBox = byId("quotes");
  if (!(P.dealer_quotes || []).length){
    quotesBox.appendChild(el("div", "empty glass", "No hay ofertas de dealers sin VU."));
  }
  (P.dealer_quotes || []).forEach(function(q){
    var r = el("article", "row glass");
    var thumb = el("div", "thumb"); thumb.appendChild(placeholder()); r.appendChild(thumb);
    var data = el("div", "data");
    var l1 = el("div", "l1");
    var prices = [];
    if (typeof q.price_usd === "number") prices.push("$" + q.price_usd.toLocaleString("en-US") + " USD");
    if (typeof q.price_mxn === "number") prices.push(money(q.price_mxn));
    l1.appendChild(el("div", "price", prices.join(" / ") || "—"));
    var t = el("div", "title", q.title || "Sin título"); t.title = q.title || "";
    l1.appendChild(t);
    data.appendChild(l1);
    var l2 = el("div", "l2");
    l2.appendChild(el("span", "tag", "DEALER"));
    l2.appendChild(document.createTextNode((q.l2 || []).join(" · ")));
    data.appendChild(l2);
    if (typeof q.mediana_venta === "number"){
      var ref = el("div", "ref");
      ref.appendChild(document.createTextNode("Mediana " + M.sale_city + ": "));
      ref.appendChild(el("b", "", money(q.mediana_venta)));
      ref.appendChild(document.createTextNode(" (" + q.n_venta + " anuncios)"));
      data.appendChild(ref);
    }
    r.appendChild(data);
    var act = el("div", "act");
    if (typeof q.url === "string" && q.url.indexOf("https://www.facebook.com/") === 0){
      var a = el("a", "btn", "Ver ↗");
      a.href = q.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      act.appendChild(a);
    }
    r.appendChild(act);
    quotesBox.appendChild(r);
  });

  function placeholder(){ var ph = el("div", "ph"); ph.innerHTML = CAR_SVG; return ph; }
  var pros = byId("pros");
  if (!(P.prospects || []).length){
    pros.appendChild(el("div", "empty glass", "No hay prospectos que alcancen la ganancia mínima."));
  }
  (P.prospects || []).forEach(function(p){
    var r = el("article", "row glass");
    var thumb = el("div", "thumb");
    if (typeof p.image === "string" && p.image.indexOf("https://") === 0){
      var img = document.createElement("img");
      img.loading = "lazy"; img.referrerPolicy = "no-referrer";
      img.alt = p.title || "Vehículo"; img.src = p.image;
      img.addEventListener("error", function(){ img.replaceWith(placeholder()); });
      thumb.appendChild(img);
    } else thumb.appendChild(placeholder());
    r.appendChild(thumb);

    var data = el("div", "data");
    var l1 = el("div", "l1");
    l1.appendChild(el("div", "price", money(p.price)));
    var t = el("div", "title", p.title || "Sin título"); t.title = p.title || "";
    l1.appendChild(t);
    data.appendChild(l1);
    if (p.price_note) l1.insertBefore(el("div", "pnote", "(" + p.price_note + ")"), t);
    var l2 = el("div", "l2");
    if (p.source === "dealer") l2.appendChild(el("span", "tag", "DEALER"));
    l2.appendChild(document.createTextNode((p.l2 || []).join(" · ")));
    data.appendChild(l2);
    var ref = el("div", "ref");
    ref.appendChild(document.createTextNode("Mediana publicada " + M.sale_city + " " + money(p.mediana_venta) + " → precio esperado ~"));
    ref.appendChild(el("b", "", money(p.precio_esperado)));
    ref.appendChild(document.createTextNode(" con " + M.negotiation_pct + "% de negociación (" + p.n_venta + " anuncios) · confianza "));
    ref.appendChild(el("span", "conf " + p.confianza, p.confianza));
    data.appendChild(ref);
    r.appendChild(data);

    var act = el("div", "act");
    var prof = el("div", "profit");
    prof.appendChild(el("div", "v", money(p.ganancia)));
    prof.appendChild(el("div", "k", p.completa ? "ganancia estimada" : "ganancia est. (solo costos capturados)"));
    act.appendChild(prof);
    if (typeof p.url === "string" && p.url.indexOf("https://www.facebook.com/") === 0){
      var a = el("a", "btn", "Ver ↗");
      a.href = p.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      act.appendChild(a);
    }
    r.appendChild(act);
    pros.appendChild(r);
  });

  // ---------- Dealers sin referencia en la ciudad de venta ----------
  byId("weak-title").textContent = "Ofertas de dealer sin referencia en " + M.sale_short;
  byId("weak-hint").textContent = "Ofertas con VU cuyo grupo tiene menos de " + M.min_sale + " anuncios en " +
    M.sale_city + ": no se calcula ganancia. Costo puesto en " + M.sale_short +
    " = costo nacionalizado + costos capturados. Ordenadas por costo puesto.";
  function weakLink(r){
    if (typeof r.url !== "string" || r.url.indexOf("https://www.facebook.com/") !== 0) return "—";
    var a = el("a", "btn", "Ver ↗");
    a.href = r.url; a.target = "_blank"; a.rel = "noopener noreferrer";
    return a;
  }
  sortableTable(byId("weak"), [
    { key: "title", label: "Oferta", num: false },
    { key: "year", label: "Año" },
    { key: "costo_nacional", label: "Costo nacionalizado", render: function(r){
        return money(r.costo_nacional) + " (" + money(r.price_mxn) + " + VU " + money(r.vu) + ")"; } },
    { key: "costo_puesto", label: "Costo puesto en " + M.sale_short, render: function(r){
        return money(r.costo_puesto) + (r.colchon_incluido ? "" : " (sin colchón)"); } },
    { key: "n_venta", label: "Anuncios " + M.sale_short },
    { key: "mediana_venta", label: "Mediana " + M.sale_short, render: function(r){
        return typeof r.mediana_venta === "number" ? money(r.mediana_venta) + " · referencia débil" : "—"; } },
    { key: "url", label: "", sort: false, render: weakLink }
  ], P.dealer_no_reference || [], "costo_puesto", false);

  // ---------- Solo en venta ----------
  byId("only-title").textContent = "Solo en " + M.sale_city;
  byId("only-hint").textContent = "Grupos con anuncios en " + M.sale_city + " pero sin oferta en " + M.buy_city + ".";
  sortableTable(byId("only"), [
    { key: "modelo", label: "Modelo", num: false, value: modelName, render: modelName },
    { key: "year_start", label: "Años", render: function(r){ return r.years; } },
    { key: "n_venta", label: "Anuncios " + M.sale_short },
    { key: "mediana_venta", label: "Mediana " + M.sale_short, render: function(r){ return money(r.mediana_venta); } }
  ], P.only_sale || [], "n_venta", true);

  byId("footer").textContent = "Estimaciones con datos de Facebook Marketplace; verifica cada carro y su legalidad (pedimento, REPUVE) antes de comprar. · Generado el " + (M.generated_at || "");
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
