"""
alerts.py - Alertas por anuncio para el reporte de CarHunter.

Las alertas NO descartan anuncios: solo los marcan para que tu decidas.
Se calculan al generar el reporte (no se guardan en la base), asi que si
cambias una regla aqui, el siguiente reporte ya la usa.

Niveles:
    "danger"  -> rojo     (titulo problematico, falla mecanica)
    "warning" -> amarillo (posible enganche / precio senuelo)
    "good"    -> verde    (precio rebajado)
    "info"    -> azul     (dato util, no es problema: p. ej. ofrece financiamiento)

Uso:
    from alerts import compute_alerts
    alerts = compute_alerts(listing)   # lista de dicts
"""

import re
import unicodedata
from datetime import datetime


# ============================================================
# REGLAS AJUSTABLES
# ============================================================

# Precio minimo "creible" segun la antiguedad del vehiculo.
# (antiguedad maxima en anos, precio minimo en USD)
# Si el precio queda por debajo, se marca como posible enganche.
# Ej: un 2022 (4 anos) en $2,500 -> sospechoso.
SUSPICIOUS_PRICE_FLOORS = [
    (4, 8000),
    (7, 5000),
    (10, 3000),
    (12, 2000),
]

# Lo mismo para anuncios en pesos mexicanos (listing["currency"] == "MXN").
# Valores iniciales, ajustables.
SUSPICIOUS_PRICE_FLOORS_MXN = [
    (4, 150000),
    (7, 90000),
    (10, 55000),
    (12, 35000),
]

# Frases que indican que el precio publicado es enganche o pago parcial.
BAIT_KEYWORDS = [
    "down payment",
    "down pmt",
    "enganche",
    "buy here pay here",
    "bhph",
    "monthly payment",
    "pagos semanales",
    "pagos mensuales",
    "weekly payments",
]

# Frases de financiamiento: muchos dealers lo ofrecen aunque el precio sea real.
# Solo generan un aviso informativo; si ADEMAS el precio es muy bajo para el
# ano, refuerzan la alerta de posible enganche.
FINANCING_KEYWORDS = [
    "financing available",
    "financing",
    "financiamiento",
    "se financia",
    "fast approvals",
    "no credit check",
    "sin credito",
    "w.a.c",
]

# Frases que indican un titulo problematico para comprar o importar.
# Nota: "rebuilt" solo no se usa, porque "rebuilt engine" es algo positivo.
TITLE_KEYWORDS = [
    "rebuilt title",
    "rebuild title",
    "rebuilt/salvage",
    "salvage",
    "branded title",
    "flood",
    "titulo reconstruido",
    "titulo rebuilt",
    "titulo salvage",
    "no title",
    "sin titulo",
    "lost title",
    "bill of sale only",
]

# Valores de title_status (pagina de detalle) que se consideran problema.
BAD_TITLE_STATUS = {
    "rebuilt",
    "salvage",
    "branded",
    "flood",
    "no title",
    "lost",
}

# Frases de falla mecanica importante.
MECHANICAL_KEYWORDS = [
    "no arranca",
    "no prende",
    "no enciende",
    "no corre",
    "doesnt start",
    "does not start",
    "will not turn on",
    "wont turn on",
    "doesnt turn on",
    "wont start",
    "will not start",
    "not running",
    "doesnt run",
    "does not run",
    "needs engine",
    "needs a new engine",
    "needs transmission",
    "needs a transmission",
    "bad transmission",
    "transmission slipping",
    "blown engine",
    "engine blown",
    "head gasket",
    "for parts",
    "parts only",
    "mechanic special",
    "necesita motor",
    "necesita transmision",
    "falla de motor",
    "falla de transmision",
    "se calienta",
    "overheat",
    "water pump",
    "bomba de agua",
]


# ============================================================
# UTILIDADES
# ============================================================

def normalize_for_search(text):
    """Minusculas, sin acentos y sin apostrofes ("won't" -> "wont")."""
    if not text:
        return ""

    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("'", "").replace("’", "")

    return text.lower()


def find_keyword(text, keywords):
    """Devuelve la primera frase encontrada (con limites de palabra) o None."""
    for keyword in keywords:
        pattern = r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])"

        if re.search(pattern, text):
            return keyword

    return None


def price_floor_for_age(age, floors=SUSPICIOUS_PRICE_FLOORS):
    """Precio minimo creible para esa antiguedad, o None si no aplica."""
    if age is None or age < 0:
        return None

    for max_age, floor in floors:
        if age <= max_age:
            return floor

    return None


def listing_currency(listing):
    """'MXN' si el anuncio esta en pesos; cualquier otro valor se trata como 'USD'."""
    currency = str(listing.get("currency") or "").strip().upper()
    return "MXN" if currency == "MXN" else "USD"


def format_money(amount, currency):
    """'$150,000 MXN' / '$4,800 USD'."""
    return f"${amount:,} {currency}"


FILLER_PRICE_MAX = 1000          # <= este precio no es un precio real
FILLER_SEQUENCE_MIN_DIGITS = 4   # 1234, 12345, 123456, 987654...


def is_filler_price(price):
    """True si el precio parece de relleno: repdigito (77777, 111111),
    secuencia de cifras consecutivas (12345, 123456, 987654) o <= FILLER_PRICE_MAX."""
    if not isinstance(price, int):
        return False
    if price <= FILLER_PRICE_MAX:
        return True

    digits = str(price)
    if len(set(digits)) == 1:
        return True

    if len(digits) >= FILLER_SEQUENCE_MIN_DIGITS:
        steps = {int(b) - int(a) for a, b in zip(digits, digits[1:])}
        if steps in ({1}, {-1}):
            return True

    return False


def _alert(code, level, label, detail):
    return {
        "code": code,
        "level": level,
        "label": label,
        "detail": detail,
    }


# ============================================================
# ALERTAS
# ============================================================

def compute_alerts(listing, current_year=None):
    """Calcula las alertas de UN anuncio.

    listing: dict con price, original_price, year, title, title_status,
             description y detail_text (los que falten se ignoran).
    Devuelve una lista de dicts {code, level, label, detail}.
    """
    if current_year is None:
        current_year = datetime.now().year

    alerts = []

    price = listing.get("price")
    original_price = listing.get("original_price")
    year = listing.get("year")
    currency = listing_currency(listing)
    floors = (
        SUSPICIOUS_PRICE_FLOORS_MXN
        if currency == "MXN"
        else SUSPICIOUS_PRICE_FLOORS
    )

    search_text = normalize_for_search(
        " ".join(
            str(part)
            for part in (
                listing.get("title"),
                listing.get("description"),
                listing.get("detail_text"),
            )
            if part
        )
    )

    # --- Titulo problematico (danger) ---
    title_status = normalize_for_search(listing.get("title_status"))
    title_keyword = find_keyword(search_text, TITLE_KEYWORDS)

    if title_status and title_status in BAD_TITLE_STATUS:
        alerts.append(_alert(
            "title",
            "danger",
            "Título " + title_status,
            "El anuncio indica título " + title_status
            + ". Puede complicar la compra o la importación.",
        ))
    elif title_keyword:
        alerts.append(_alert(
            "title",
            "danger",
            "Título problemático",
            f'El texto menciona "{title_keyword}".',
        ))

    # --- Falla mecanica (danger) ---
    mechanical_keyword = find_keyword(search_text, MECHANICAL_KEYWORDS)

    if mechanical_keyword:
        alerts.append(_alert(
            "mechanical",
            "danger",
            "Falla mecánica",
            f'El texto menciona "{mechanical_keyword}".',
        ))

    # --- Posible enganche (warning) ---
    bait_keyword = find_keyword(search_text, BAIT_KEYWORDS)
    financing_keyword = find_keyword(search_text, FINANCING_KEYWORDS)
    age = (current_year - year) if isinstance(year, int) else None
    floor = price_floor_for_age(age, floors)
    filler_price = is_filler_price(price)
    # Un precio de relleno no dice nada del precio real: no se evalua como "muy bajo"
    price_too_low = (
        isinstance(price, int) and not filler_price
        and floor is not None and price < floor
    )

    if bait_keyword:
        alerts.append(_alert(
            "bait",
            "warning",
            "Posible enganche",
            f'El texto menciona "{bait_keyword}". El precio real puede ser mayor.',
        ))
    elif price_too_low:
        detail = (
            f"{format_money(price, currency)} es muy bajo para un {year}. "
            "Puede ser enganche, mensualidad o fraude."
        )
        if financing_keyword:
            detail += f' Ademas menciona "{financing_keyword}".'
        alerts.append(_alert("bait", "warning", "Posible enganche", detail))
    elif financing_keyword:
        alerts.append(_alert(
            "financing",
            "info",
            "Ofrece financiamiento",
            "Probablemente es un dealer. Confirma que el precio publicado es el precio de contado.",
        ))

    # --- Precio de relleno (warning) ---
    if filler_price:
        alerts.append(_alert(
            "filler_price",
            "warning",
            "Precio de relleno",
            f"{format_money(price, currency)} no parece un precio real. Pregunta el precio al vendedor.",
        ))

    # --- Rebajado (good) ---
    if (
        isinstance(price, int)
        and isinstance(original_price, int)
        and original_price > price
    ):
        drop = original_price - price
        alerts.append(_alert(
            "reduced",
            "good",
            f"Rebajado {format_money(drop, currency)}",
            f"Antes {format_money(original_price, currency)}.",
        ))

    return alerts
