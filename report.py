"""
report.py - Genera el reporte HTML de CarHunter (diseno "liquid glass").

Uso normal: main.py lo llama al terminar cada busqueda.

Uso independiente (sin hacer scraping, solo lee la base de datos):
    python report.py            -> reporte de la ultima busqueda y lo abre
    python report.py --all      -> reporte con TODOS los anuncios guardados
    python report.py --no-open  -> lo genera sin abrir el navegador

El HTML es un solo archivo, sin dependencias externas. Se guarda en la
carpeta reports/ (ignorada por git).
"""

import argparse
import json
import os
import webbrowser
from datetime import datetime
from pathlib import Path

from alerts import compute_alerts


REPORTS_DIR = "reports"
DESCRIPTION_SNIPPET = 280

CITY_LABELS = {
    "sanluispotosi": "San Luis Potosí",
    "ciudadjuarez": "Ciudad Juárez",
    "elpaso": "El Paso",
    "houston": "Houston",
    "dallas": "Dallas",
    "sanantonio": "San Antonio",
    "austin": "Austin",
    "albuquerque": "Albuquerque",
    "phoenix": "Phoenix",
    "tucson": "Tucson",
    "la": "Los Ángeles",
    "sandiego": "San Diego",
    "fresno": "Fresno",
    "sanjose": "San José",
}


def city_label(slug):
    """Nombre legible de la ciudad; slugs desconocidos se muestran tal cual."""
    if not slug:
        return None
    return CITY_LABELS.get(slug, slug)

MONTHS_ES = [
    "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
]


# ============================================================
# PREPARACION DE DATOS
# ============================================================

def format_datetime_es(value):
    """27 nov 2026, 16:58"""
    if value is None:
        return ""
    if value.tzinfo is not None:
        value = value.astimezone()
    return (
        f"{value.day} {MONTHS_ES[value.month - 1]} {value.year}, "
        f"{value.hour:02d}:{value.minute:02d}"
    )


def _snippet(text, limit=DESCRIPTION_SNIPPET):
    if not text:
        return None
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    return text[:limit - 1].rstrip() + "…"


def seen_relative(value, now=None):
    """'visto hoy' / 'hace 1 día' / 'hace N días' a partir de first_seen_at."""
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone()
        now = (now or datetime.now().astimezone()).astimezone()
    else:
        now = now or datetime.now()
        if now.tzinfo is not None:
            now = now.astimezone().replace(tzinfo=None)
    days = (now.date() - value.date()).days
    if days <= 0:
        return "visto hoy"
    if days == 1:
        return "hace 1 día"
    return f"hace {days} días"


def prepare_listing(row, run_started_at=None):
    """Convierte una fila de la base en el dict que usa el HTML."""
    first_seen = row.get("first_seen_at")

    is_new = bool(
        run_started_at is not None
        and first_seen is not None
        and first_seen >= run_started_at
    )

    return {
        "id": row.get("facebook_item_id"),
        "url": row.get("url"),
        "title": row.get("title"),
        "price": row.get("price"),
        "original_price": row.get("original_price"),
        "location": row.get("location"),
        "search_location": row.get("search_location"),
        "city_label": city_label(row.get("search_location")),
        "currency": row.get("currency"),
        "year": row.get("year"),
        "brand": row.get("brand"),
        "model": row.get("model"),
        "mileage": row.get("mileage"),
        "transmission": row.get("transmission"),
        "fuel_type": row.get("fuel_type"),
        "title_status": row.get("title_status"),
        "image": row.get("image_url"),
        "description": _snippet(row.get("description")),
        "is_new": is_new,
        "first_seen": format_datetime_es(first_seen),
        "seen_relative": seen_relative(first_seen),
        "alerts": compute_alerts(row),
    }


def summarize(listings):
    prices = sorted(
        item["price"] for item in listings if isinstance(item["price"], int)
    )
    median = None
    if prices:
        middle = len(prices) // 2
        median = (
            prices[middle]
            if len(prices) % 2
            else (prices[middle - 1] + prices[middle]) // 2
        )

    return {
        "total": len(listings),
        "new": sum(1 for item in listings if item["is_new"]),
        "with_alerts": sum(
            1 for item in listings
            if any(a["level"] in ("danger", "warning") for a in item["alerts"])
        ),
        "median_price": median,
    }


# ============================================================
# HTML
# ============================================================

def _json_for_script(data):
    """JSON seguro para incrustar dentro de <script> (evita cerrar la etiqueta)."""
    text = json.dumps(data, ensure_ascii=False, default=str)
    return text.replace("</", "<\\/")


def build_html(listings, meta):
    """Devuelve el HTML completo como texto. Funcion pura (no toca disco ni BD)."""
    payload = {
        "meta": meta,
        "summary": summarize(listings),
        "listings": listings,
    }

    return HTML_TEMPLATE.replace("__PAYLOAD__", _json_for_script(payload))


def write_report(rows, run_started_at=None, min_price=None, max_price=None,
                 location=None, open_browser=True, currency="USD"):
    """Genera el reporte a partir de filas de la base y lo guarda en reports/.

    El encabezado muestra las ciudades reales de los anuncios (search_location).
    location (slug o lista de slugs) solo se usa si ningun anuncio la trae.
    Devuelve la ruta del archivo.
    """
    listings = [prepare_listing(row, run_started_at) for row in rows]

    row_cities = sorted(
        {item["city_label"] for item in listings if item["city_label"]},
        key=str.casefold,
    )
    if row_cities:
        location_label = ", ".join(row_cities)
    elif isinstance(location, (list, tuple)):
        location_label = ", ".join(
            city_label(slug) for slug in location if slug
        ) or None
    else:
        location_label = city_label(location)

    now = datetime.now()
    meta = {
        "location": location_label,
        "min_price": min_price,
        "max_price": max_price,
        "generated_at": format_datetime_es(now),
        "run_started_at": format_datetime_es(run_started_at),
        "currency": currency or "USD",
    }

    os.makedirs(REPORTS_DIR, exist_ok=True)
    path = Path(REPORTS_DIR) / f"carhunter_{now:%Y%m%d_%H%M%S}.html"
    path.write_text(build_html(listings, meta), encoding="utf-8")

    if open_browser:
        webbrowser.open(path.resolve().as_uri())

    return str(path)


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CarHunter · Reporte</title>
<style>
:root{
  --text:#f3f6ff;
  --muted:rgba(232,238,255,.62);
  --faint:rgba(232,238,255,.38);
  --glass:linear-gradient(140deg,rgba(255,255,255,.16),rgba(255,255,255,.05) 55%,rgba(255,255,255,.08));
  --stroke:rgba(255,255,255,.20);
  --accent:#8fd0ff;
  --danger:#ff7a8a;
  --warning:#ffd36b;
  --good:#6ff2b4;
  --radius:28px;
}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{
  font-family:-apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI Variable Display","Segoe UI",Inter,Roboto,sans-serif;
  color:var(--text);
  background:#060814;
  -webkit-font-smoothing:antialiased;
  overflow-x:hidden;
}

/* ---------- Fondo liquido ---------- */
.bg{position:fixed;inset:0;z-index:-1;overflow:hidden;
  background:radial-gradient(120% 80% at 50% -10%,#1b2350 0%,#0a0d1f 55%,#05060f 100%)}
.blob{position:absolute;border-radius:50%;filter:blur(70px);opacity:.75;mix-blend-mode:screen;
  animation:float 22s ease-in-out infinite alternate}
.b1{width:46vw;height:46vw;left:-10vw;top:-8vw;background:radial-gradient(circle at 30% 30%,#3d7bff,#1d2bff00 70%)}
.b2{width:40vw;height:40vw;right:-8vw;top:10vh;background:radial-gradient(circle at 60% 40%,#b14dff,#b14dff00 70%);animation-duration:28s}
.b3{width:38vw;height:38vw;left:25vw;bottom:-14vw;background:radial-gradient(circle at 50% 50%,#00d4c8,#00d4c800 70%);animation-duration:32s}
.b4{width:26vw;height:26vw;right:18vw;bottom:8vh;background:radial-gradient(circle,#ff5c9a,#ff5c9a00 70%);opacity:.45;animation-duration:26s}
@keyframes float{
  0%{transform:translate(0,0) scale(1)}
  50%{transform:translate(4vw,-3vh) scale(1.08)}
  100%{transform:translate(-3vw,4vh) scale(.95)}
}
@media (prefers-reduced-motion:reduce){.blob{animation:none}}

/* ---------- Vidrio ---------- */
.glass{
  position:relative;
  background:var(--glass);
  -webkit-backdrop-filter:blur(26px) saturate(180%);
  backdrop-filter:blur(26px) saturate(180%);
  border:1px solid var(--stroke);
  border-radius:var(--radius);
  box-shadow:
    0 18px 50px rgba(0,0,0,.38),
    inset 0 1px 0 rgba(255,255,255,.45),
    inset 0 -1px 0 rgba(255,255,255,.06),
    inset 0 0 30px rgba(255,255,255,.04);
}
.glass::before{ /* brillo especular */
  content:"";position:absolute;inset:0;border-radius:inherit;pointer-events:none;
  background:
    radial-gradient(120% 60% at 0% 0%,rgba(255,255,255,.22),transparent 45%),
    radial-gradient(80% 40% at 100% 100%,rgba(255,255,255,.07),transparent 60%);
}

.wrap{max-width:1280px;margin:0 auto;padding:32px 22px 60px}

/* ---------- Encabezado ---------- */
header.hero{padding:28px 30px;display:flex;flex-wrap:wrap;gap:24px;align-items:center;justify-content:space-between}
.brand{display:flex;gap:16px;align-items:center}
.logo{width:56px;height:56px;border-radius:18px;display:grid;place-items:center;
  background:linear-gradient(145deg,rgba(143,208,255,.55),rgba(177,77,255,.45));
  box-shadow:inset 0 1px 0 rgba(255,255,255,.6),0 8px 24px rgba(61,123,255,.35)}
.logo svg{width:30px;height:30px}
h1{margin:0;font-size:30px;letter-spacing:-.02em;font-weight:700}
.sub{margin-top:4px;color:var(--muted);font-size:14px}
.stats{display:flex;flex-wrap:wrap;gap:12px}
.stat{padding:12px 18px;border-radius:20px;min-width:118px}
.stat .v{font-size:24px;font-weight:700;letter-spacing:-.02em}
.stat .l{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.08em;margin-top:2px}
.stat.new .v{color:var(--accent)}
.stat.warn .v{color:var(--warning)}

/* ---------- Barra de herramientas ---------- */
.toolbar{position:sticky;top:14px;z-index:10;margin:22px 0 26px;padding:12px;border-radius:24px;
  display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.search{flex:1 1 240px;display:flex;align-items:center;gap:10px;padding:0 16px;height:44px;border-radius:16px;
  background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.12)}
.search input{flex:1;background:none;border:0;outline:0;color:var(--text);font:inherit;font-size:15px}
.search input::placeholder{color:var(--faint)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{height:44px;padding:0 16px;border-radius:16px;border:1px solid rgba(255,255,255,.12);
  background:rgba(255,255,255,.06);color:var(--muted);font:inherit;font-size:14px;font-weight:600;
  cursor:pointer;transition:all .18s ease;display:flex;align-items:center;gap:8px}
.chip:hover{background:rgba(255,255,255,.12);color:var(--text)}
.chip.on{color:#0b1020;background:linear-gradient(145deg,#ffffff,#cfe6ff);border-color:#fff;
  box-shadow:0 6px 20px rgba(143,208,255,.35),inset 0 1px 0 #fff}
.chip .n{font-size:12px;opacity:.7}
select{height:44px;border-radius:16px;padding:0 14px;font:inherit;font-size:14px;font-weight:600;
  color:var(--text);background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.12);outline:0;cursor:pointer}
select option{color:#0b1020}
.count{color:var(--muted);font-size:13px;margin:0 0 14px 6px}

/* ---------- Lista ---------- */
.list{display:flex;flex-direction:column;gap:12px}
.row{--radius:22px;padding:12px;display:grid;grid-template-columns:168px minmax(0,1fr) auto;gap:18px;align-items:center;
  transition:background .2s ease}
.row:hover{background:linear-gradient(140deg,rgba(255,255,255,.22),rgba(255,255,255,.09) 55%,rgba(255,255,255,.12))}
.thumb{position:relative;width:168px;height:112px;border-radius:16px;overflow:hidden;background:rgba(255,255,255,.05)}
.thumb img{width:100%;height:100%;object-fit:cover;display:block}
.ph{width:100%;height:100%;display:grid;place-items:center;
  background:linear-gradient(140deg,rgba(61,123,255,.25),rgba(177,77,255,.18),rgba(0,212,200,.18))}
.ph svg{width:44px;height:44px;opacity:.55}
.badge{position:absolute;top:7px;left:7px;padding:4px 9px;border-radius:999px;font-size:10px;font-weight:800;
  letter-spacing:.1em;color:#06101f;background:linear-gradient(145deg,#d8f0ff,#8fd0ff);
  box-shadow:0 4px 16px rgba(143,208,255,.55),inset 0 1px 0 #fff}
.data{min-width:0;display:flex;flex-direction:column;gap:7px}
.l1{display:flex;align-items:baseline;gap:12px;min-width:0}
.price{font-size:22px;font-weight:750;letter-spacing:-.02em;white-space:nowrap;flex:none}
.was{color:var(--faint);text-decoration:line-through;font-size:14px;white-space:nowrap;flex:none}
.title{font-size:16px;font-weight:600;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.l2{font-size:13px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.l3{display:flex;flex-wrap:wrap;gap:6px}
.apill{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;font-weight:650;padding:3px 9px;border-radius:999px;
  border:1px solid transparent;cursor:help;white-space:nowrap}
.apill.danger{background:rgba(255,90,110,.14);border-color:rgba(255,122,138,.30);color:var(--danger)}
.apill.warning{background:rgba(255,200,80,.12);border-color:rgba(255,211,107,.28);color:var(--warning)}
.apill.good{background:rgba(80,240,170,.11);border-color:rgba(111,242,180,.26);color:var(--good)}
.apill.info{background:rgba(120,190,255,.11);border-color:rgba(143,208,255,.26);color:var(--accent)}
.dot{width:6px;height:6px;border-radius:50%;flex:none;background:currentColor;box-shadow:0 0 8px currentColor}
.act{align-self:center}
a.btn{white-space:nowrap;flex:none;display:inline-flex;align-items:center;gap:6px;text-decoration:none;color:var(--text);font-weight:650;font-size:13px;
  padding:10px 14px;border-radius:14px;background:rgba(255,255,255,.10);border:1px solid rgba(255,255,255,.18);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.3);transition:background .18s ease}
a.btn:hover{background:rgba(255,255,255,.2)}
.empty{padding:48px;text-align:center;color:var(--muted)}
footer{margin-top:40px;text-align:center;color:var(--faint);font-size:12px}

@media (max-width:640px){
  .wrap{padding:18px 12px 40px}
  header.hero{padding:22px}
  h1{font-size:24px}
  .stat{min-width:0;flex:1 1 40%}
  .row{grid-template-columns:96px minmax(0,1fr);gap:12px;align-items:start}
  .thumb{width:96px;height:72px;border-radius:12px}
  .ph svg{width:30px;height:30px}
  .badge{top:4px;left:4px;padding:3px 6px;font-size:8.5px}
  .l1{flex-wrap:wrap;gap:2px 10px}
  .title{flex-basis:100%}
  .price{font-size:19px}
  .l2{white-space:normal}
  .act{grid-column:1/-1}
  .act a.btn{width:100%;justify-content:center}
}
</style>
</head>
<body>
<div class="bg"><div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div><div class="blob b4"></div></div>

<div class="wrap">
  <header class="hero glass">
    <div class="brand">
      <div class="logo" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M5 16l1.5-5.2A2 2 0 0 1 8.4 9.4h7.2a2 2 0 0 1 1.9 1.4L19 16"/>
          <rect x="3" y="16" width="18" height="4" rx="1.5"/>
          <circle cx="7.5" cy="18" r=".6" fill="#fff"/><circle cx="16.5" cy="18" r=".6" fill="#fff"/>
        </svg>
      </div>
      <div>
        <h1>CarHunter</h1>
        <div class="sub" id="sub"></div>
      </div>
    </div>
    <div class="stats" id="stats"></div>
  </header>

  <div class="toolbar glass">
    <label class="search">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="rgba(232,238,255,.6)" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
      <input id="q" type="search" placeholder="Buscar marca, modelo o ciudad…" autocomplete="off">
    </label>
    <div class="chips" id="chips"></div>
    <div class="chips" id="cities" aria-label="Ciudades"></div>
    <select id="sort" aria-label="Ordenar">
      <option value="new">Nuevos primero</option>
      <option value="price_asc">Precio: menor a mayor</option>
      <option value="price_desc">Precio: mayor a menor</option>
      <option value="year_desc">Año: más reciente</option>
      <option value="year_asc">Año: más antiguo</option>
    </select>
  </div>

  <div class="count" id="count"></div>
  <main class="list" id="list"></main>
  <footer id="footer"></footer>
</div>

<script type="application/json" id="payload">__PAYLOAD__</script>
<script>
(function(){
  "use strict";
  var P = JSON.parse(document.getElementById("payload").textContent);
  var M = P.meta || {}, S = P.summary || {}, L = P.listings || [];

  var CAR_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 16l1.5-5.2A2 2 0 0 1 8.4 9.4h7.2a2 2 0 0 1 1.9 1.4L19 16"/><rect x="3" y="16" width="18" height="4" rx="1.5"/></svg>';

  // "$240,000 MXN" / "$4,800 USD" (sin moneda si cur esta vacio)
  function money(n, cur){
    if (typeof n !== "number") return "—";
    return "$" + n.toLocaleString("en-US") + (cur ? " " + cur : "");
  }
  function cur(item){ return (item && item.currency) || M.currency || "USD"; }
  function el(tag, cls, text){
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function norm(s){
    return String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  }
  function hasLevel(item, levels){
    return (item.alerts || []).some(function(a){ return levels.indexOf(a.level) >= 0; });
  }
  function hasCode(item, code){
    return (item.alerts || []).some(function(a){ return a.code === code; });
  }

  // ---------- Encabezado ----------
  var subParts = [];
  if (M.location) subParts.push(M.location);
  if (typeof M.min_price === "number" && typeof M.max_price === "number")
    subParts.push(money(M.min_price) + " – " + money(M.max_price, M.currency || "USD"));
  if (M.run_started_at) subParts.push("Búsqueda: " + M.run_started_at);
  document.getElementById("sub").textContent = subParts.join("  ·  ");

  var stats = [
    ["", S.total, "Anuncios"],
    ["new", S.new, "Nuevos"],
    ["warn", S.with_alerts, "Con alertas"],
    ["", money(S.median_price, M.currency || "USD"), "Precio mediano"]
  ];
  var statsBox = document.getElementById("stats");
  stats.forEach(function(s){
    var box = el("div", "stat glass " + s[0]);
    box.appendChild(el("div", "v", s[1] === undefined || s[1] === null ? "—" : s[1]));
    box.appendChild(el("div", "l", s[2]));
    statsBox.appendChild(box);
  });

  document.getElementById("footer").textContent =
    "Generado el " + (M.generated_at || "") + " · CarHunter · Los precios y alertas son orientativos: verifica siempre con el vendedor.";

  // ---------- Filtros ----------
  var FILTERS = [
    ["all", "Todos", function(){ return true; }],
    ["new", "Nuevos", function(i){ return i.is_new; }],
    ["clean", "Sin alertas", function(i){ return !hasLevel(i, ["danger", "warning"]); }],
    ["reduced", "Rebajados", function(i){ return hasCode(i, "reduced"); }],
    ["alerts", "Con alertas", function(i){ return hasLevel(i, ["danger", "warning"]); }]
  ];
  var state = { filter: S.new > 0 ? "new" : "all", sort: "new", q: "", city: "" };

  var chipsBox = document.getElementById("chips");
  FILTERS.forEach(function(f){
    var b = el("button", "chip");
    b.type = "button";
    b.dataset.key = f[0];
    b.appendChild(el("span", "", f[1]));
    b.appendChild(el("span", "n", L.filter(f[2]).length));
    b.addEventListener("click", function(){ state.filter = f[0]; render(); });
    chipsBox.appendChild(b);
  });

  // Chips de ciudad (solo si hay 2 o mas ciudades)
  var citiesBox = document.getElementById("cities");
  var cityMap = {}, cityOrder = [];
  L.forEach(function(i){
    var k = i.search_location;
    if (!k) return;
    if (!cityMap[k]){ cityMap[k] = { label: i.city_label || k, n: 0 }; cityOrder.push(k); }
    cityMap[k].n++;
  });
  if (cityOrder.length >= 2){
    cityOrder.sort(function(a, b){ return cityMap[a].label.localeCompare(cityMap[b].label, "es"); });
    [["", "Todas", L.length]].concat(cityOrder.map(function(k){ return [k, cityMap[k].label, cityMap[k].n]; }))
      .forEach(function(c){
        var b = el("button", "chip");
        b.type = "button";
        b.dataset.key = c[0];
        b.appendChild(el("span", "", c[1]));
        b.appendChild(el("span", "n", c[2]));
        b.addEventListener("click", function(){ state.city = c[0]; render(); });
        citiesBox.appendChild(b);
      });
  } else {
    citiesBox.style.display = "none";
  }

  document.getElementById("q").addEventListener("input", function(e){ state.q = norm(e.target.value); render(); });
  document.getElementById("sort").addEventListener("change", function(e){ state.sort = e.target.value; render(); });

  var SORTS = {
    new: function(a, b){ return (b.is_new - a.is_new) || ((a.price || 0) - (b.price || 0)); },
    price_asc: function(a, b){ return (a.price || 0) - (b.price || 0); },
    price_desc: function(a, b){ return (b.price || 0) - (a.price || 0); },
    year_desc: function(a, b){ return (b.year || 0) - (a.year || 0); },
    year_asc: function(a, b){ return (a.year || 0) - (b.year || 0); }
  };

  // ---------- Fila ----------
  function placeholder(){ var ph = el("div", "ph"); ph.innerHTML = CAR_SVG; return ph; }

  function row(item){
    var r = el("article", "row glass");

    var thumb = el("div", "thumb");
    if (typeof item.image === "string" && item.image.indexOf("https://") === 0){
      var img = document.createElement("img");
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";
      img.alt = item.title || "Vehículo";
      img.src = item.image;
      img.addEventListener("error", function(){ img.replaceWith(placeholder()); });
      thumb.appendChild(img);
    } else {
      thumb.appendChild(placeholder());
    }
    if (item.is_new) thumb.appendChild(el("div", "badge", "NUEVO"));
    r.appendChild(thumb);

    var data = el("div", "data");

    // Linea 1: precio, precio anterior, titulo
    var l1 = el("div", "l1");
    l1.appendChild(el("div", "price", money(item.price, cur(item))));
    if (typeof item.original_price === "number" && typeof item.price === "number" && item.original_price > item.price)
      l1.appendChild(el("div", "was", money(item.original_price, cur(item))));
    var t = el("div", "title", item.title || "Sin título");
    t.title = item.title || "";
    l1.appendChild(t);
    data.appendChild(l1);

    // Linea 2: ciudad · ubicacion · millas · transmision · antiguedad
    var parts = [];
    if (item.city_label) parts.push(item.city_label);
    if (item.location) parts.push(item.location);
    if (typeof item.mileage === "number") parts.push(item.mileage.toLocaleString("en-US") + " mi");
    if (item.transmission) parts.push(item.transmission);
    if (item.seen_relative) parts.push(item.seen_relative);
    if (parts.length) data.appendChild(el("div", "l2", parts.join(" · ")));

    // Linea 3: alertas compactas (detalle en tooltip)
    if (item.alerts && item.alerts.length){
      var l3 = el("div", "l3");
      item.alerts.forEach(function(a){
        var p = el("span", "apill " + a.level);
        p.appendChild(el("i", "dot"));
        p.appendChild(el("span", "", a.label));
        if (a.detail) p.title = String(a.detail);
        l3.appendChild(p);
      });
      data.appendChild(l3);
    }
    r.appendChild(data);

    var act = el("div", "act");
    if (typeof item.url === "string" && item.url.indexOf("https://www.facebook.com/") === 0){
      var a = el("a", "btn", "Ver ↗");
      a.href = item.url; a.target = "_blank"; a.rel = "noopener noreferrer";
      act.appendChild(a);
    }
    r.appendChild(act);
    return r;
  }

  // ---------- Render ----------
  function render(){
    Array.prototype.forEach.call(chipsBox.children, function(b){
      b.classList.toggle("on", b.dataset.key === state.filter);
    });
    Array.prototype.forEach.call(citiesBox.children, function(b){
      b.classList.toggle("on", b.dataset.key === state.city);
    });
    var f = FILTERS.filter(function(x){ return x[0] === state.filter; })[0];
    var items = L.filter(f[2]).filter(function(i){
      if (state.city && i.search_location !== state.city) return false;
      if (!state.q) return true;
      return norm([i.title, i.brand, i.model, i.location, i.search_location, i.city_label, i.year].join(" ")).indexOf(state.q) >= 0;
    }).sort(SORTS[state.sort]);

    var list = document.getElementById("list");
    list.replaceChildren();
    if (!items.length){
      list.appendChild(el("div", "empty glass", "No hay anuncios con este filtro."));
    } else {
      items.forEach(function(i){ list.appendChild(row(i)); });
    }
    document.getElementById("count").textContent = "Mostrando " + items.length + " de " + L.length;
  }

  render();
})();
</script>
</body>
</html>
"""


# ============================================================
# USO INDEPENDIENTE
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Genera el reporte HTML desde la base de datos (sin scraping)."
    )
    parser.add_argument("--all", action="store_true",
                        help="Incluir todos los anuncios guardados.")
    parser.add_argument("--no-open", action="store_true",
                        help="No abrir el navegador.")
    args = parser.parse_args()

    from config import MIN_PRICE, MAX_PRICE
    from database import fetch_all_listings, fetch_latest_run, fetch_run_listings

    latest = None if args.all else fetch_latest_run()

    if latest:
        rows = fetch_run_listings(latest["started_at"])
        path = write_report(
            rows,
            run_started_at=latest["started_at"],
            min_price=latest["min_price"],
            max_price=latest["max_price"],
            open_browser=not args.no_open,
            currency=latest.get("currency") or "USD",
        )
    else:
        rows = fetch_all_listings()
        path = write_report(
            rows,
            min_price=MIN_PRICE,
            max_price=MAX_PRICE,
            open_browser=not args.no_open,
        )

    print(f"Reporte: {path} ({len(rows)} anuncios)")


if __name__ == "__main__":
    main()
