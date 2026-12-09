"""
dealer_parser.py - Parseo de publicaciones de DEALERS (paginas de Facebook).

Funciones puras (sin navegador ni BD). Formato observado ("El Remate Motors"):

    2019 Chevrolet Equinox LS #3392
    TÍTULO LIMPIO/ CLEAN TITLE
    $5,000 [🇺🇸] o $100,000 [🇲🇽]           <- 1er monto USD, 2o MXN
    ... pedimento VU nacional por aduana $43,500
    O fronterizo VF $22,500

Las banderas pueden no venir en el texto; se ignoran.
"""

import re
import unicodedata

from normalizer import extract_brand, extract_model, extract_year


# Un solo monto sin contexto: <= este valor se asume USD, si no MXN.
SINGLE_AMOUNT_USD_MAX = 60000

YEAR_LINE_RE = re.compile(r"\b(?:19|20)\d{2}\b")
STOCK_RE = re.compile(r"#\s*(\d+)")
AMOUNT_RE = re.compile(r"(?:(US|MX)\s?)?\$\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", re.IGNORECASE)
VU_RE = re.compile(r"\bVU\b")
VF_RE = re.compile(r"\bVF\b")
SEE_MORE_END_RE = re.compile(r"(?:Ver más|See more)\s*$", re.IGNORECASE)
SEE_LESS_END_RE = re.compile(r"\s*(?:Ver menos|See less)\s*$", re.IGNORECASE)
TOGGLE_RE = re.compile(r"\s*(?:…\s*)?(?:Ver más|Ver menos|See more|See less)\s*$", re.IGNORECASE)

# Banderas (indicadores regionales), emojis y simbolos graficos
EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U00002B00-\U00002BFF️‍]"
)

# Datos personales que NO se guardan
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CONTACT_WORDS_RE = re.compile(r"whats\s?app|wa\.me|tel[eé]fono|\bcel\b|llama", re.IGNORECASE)
ADDRESS_RE = re.compile(
    r"^\s*\d{1,6}\s+\S.*,\s*[A-Za-z .]+,\s*[A-Z]{2}\b"         # "1234 Calle X, El Paso, TX"
    r"|\b(?:calle|street|st\.|ave\.?|avenue|avenida|av\.|blvd|boulevard|road|rd\.|drive|dr\.)\s",
    re.IGNORECASE,
)


def _fold(text):
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return " ".join(text.lower().split())


def strip_emojis(text):
    return EMOJI_RE.sub("", text or "")


def is_truncated(text):
    text = (text or "").strip()
    return bool(SEE_MORE_END_RE.search(text)) or "…" in text


def _title_line(lines):
    for line in lines:
        if YEAR_LINE_RE.search(line):
            return line
    return None


def _clean_title(line):
    title = STOCK_RE.sub("", line)
    title = TOGGLE_RE.sub("", title)
    title = title.replace("…", "")
    return " ".join(title.split()) or None


def _to_int(digits):
    return int(digits.replace(",", ""))


def parse_amounts(text):
    """Devuelve (price_usd, price_mxn, vu_mxn, vf_mxn) a partir del texto (ya sin emojis).

    Un monto es VU/VF si en su renglon, entre el monto anterior y el, aparece "VU"/"VF".
    De los demas: 1o = USD, 2o = MXN (prefijo US$/MX$ manda). Si hay uno solo,
    <= SINGLE_AMOUNT_USD_MAX es USD y si no MXN.
    """
    vu = vf = None
    general = []

    for line in text.splitlines():
        previous_end = 0
        for match in AMOUNT_RE.finditer(line):
            context = line[previous_end:match.start()]
            previous_end = match.end()
            amount = _to_int(match.group(2))
            prefix = (match.group(1) or "").upper()

            if VU_RE.search(context):
                vu = amount if vu is None else vu
            elif VF_RE.search(context):
                vf = amount if vf is None else vf
            else:
                general.append((prefix, amount))

    usd = mxn = None
    explicit = [(p, a) for p, a in general if p]
    if explicit:
        for prefix, amount in explicit:
            if prefix == "US" and usd is None:
                usd = amount
            elif prefix == "MX" and mxn is None:
                mxn = amount
    elif len(general) == 1:
        amount = general[0][1]
        if amount <= SINGLE_AMOUNT_USD_MAX:
            usd = amount
        else:
            mxn = amount
    elif len(general) >= 2:
        usd, mxn = general[0][1], general[1][1]

    return usd, mxn, vu, vf


def title_status_of(text):
    folded = _fold(text)
    if "salvage" in folded:
        return "salvage"
    if "rebuilt" in folded or "reconstruido" in folded:
        return "rebuilt"
    if "titulo limpio" in folded or "clean title" in folded:
        return "clean"
    return None


def sanitize_post_text(text):
    """Texto para guardar: sin emojis, telefonos, correos ni direcciones."""
    kept = []
    for line in strip_emojis(text).splitlines():
        line = SEE_LESS_END_RE.sub("", line)
        if CONTACT_WORDS_RE.search(line) or ADDRESS_RE.search(line):
            continue
        line = EMAIL_RE.sub("", line)
        line = PHONE_RE.sub("", line)
        line = " ".join(line.split())
        if line:
            kept.append(line)
    return "\n".join(kept)


def parse_dealer_post(text):
    """Parsea UNA publicacion. Devuelve dict, o None si no parece un carro."""
    if not text or not text.strip():
        return None

    clean = strip_emojis(text)
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    line = _title_line(lines)
    if not line:
        return None

    title = _clean_title(line)
    year = extract_year(title)
    brand = extract_brand(title)
    stock_match = STOCK_RE.search(line) or STOCK_RE.search(clean)
    stock = stock_match.group(1) if stock_match else None

    # Sin anio valido, o sin marca ni numero de stock: no es un carro
    if year is None or (brand is None and stock is None):
        return None

    usd, mxn, vu, vf = parse_amounts(clean)

    return {
        "title": title,
        "stock_number": stock,
        "year": year,
        "brand": brand,
        "model": extract_model(title, brand) if brand else None,
        "price_usd": usd,
        "price_mxn": mxn,
        "vu_nacional_mxn": vu,
        "vf_fronterizo_mxn": vf,
        "costo_nacional_mxn": mxn + vu if mxn is not None and vu is not None else None,
        "title_status": title_status_of(clean),
        "truncated": is_truncated(text),
        "post_text": sanitize_post_text(text),
    }
