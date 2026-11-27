"""
detail_parser.py - Interpreta el texto de la PAGINA DE DETALLE de un anuncio.

Funcion principal (pura, sin navegador ni base de datos):
    parse_detail_text(text) -> dict

Entrada: el inner_text completo de la pagina (document.body), tal como lo
entrega Playwright. Funciona con la interfaz de Facebook en espanol o ingles.

Formato observado (El Paso, interfaz en espanol):

    2016 Ford explorer
    $3,800
    Publicado hace 2 dias en Canutillo, TX
    Enviar mensaje
    Informacion sobre este vehiculo
    144,000 millas
    Transmision automatica
    Color del exterior: Black · Color del interior: Black
    Tipo de combustible: Gasolina
    Estado: Malo
    Titulo limpio
    Este vehiculo no tiene ningun dano ni problema importante.
    Descripcion del vendedor
    <texto libre del vendedor>
     Ver mas
    Canutillo, TX · La ubicacion es aproximada
    Informacion del vendedor
    ...  (nombre del vendedor, publicidad, "Sugerencias de hoy" con OTROS autos)

Importante: solo se analiza la parte del anuncio. El menu lateral, los datos
del vendedor y las "Sugerencias de hoy" se descartan, para que los titulos de
otros autos no generen alertas falsas ni se guarde el nombre del vendedor.
"""

import re
import unicodedata


# ============================================================
# MARCADORES DE SECCION (espanol / ingles)
# ============================================================

INFO_HEADERS = {
    "informacion sobre este vehiculo",
    "about this vehicle",
}

DESCRIPTION_HEADERS = {
    "descripcion del vendedor",
    "sellers description",
    "seller's description",
}

# Fin de la descripcion
DESCRIPTION_END = {
    "ver mas",
    "ver menos",
    "see more",
    "see less",
}

# Fin de toda la parte del anuncio
LISTING_END = {
    "informacion del vendedor",
    "seller information",
    "detalles del vendedor",
    "seller details",
    "sugerencias de hoy",
    "todays picks",
}

LOCATION_APPROX_SUFFIXES = (
    "la ubicacion es aproximada",
    "location is approximate",
)


# ============================================================
# TABLAS DE TRADUCCION A VALORES CANONICOS
# ============================================================

CONDITION_MAP = {
    "nuevo": "new",
    "como nuevo": "like new",
    "excelente": "excellent",
    "muy bueno": "very good",
    "bueno": "good",
    "aceptable": "fair",
    "regular": "fair",
    "malo": "poor",
    "new": "new",
    "like new": "like new",
    "excellent": "excellent",
    "very good": "very good",
    "good": "good",
    "fair": "fair",
    "poor": "poor",
}

FUEL_MAP = {
    "gasolina": "gasoline",
    "gasoline": "gasoline",
    "gas": "gasoline",
    "diesel": "diesel",
    "electrico": "electric",
    "electric": "electric",
    "hibrido": "hybrid",
    "hybrid": "hybrid",
    "hibrido enchufable": "plug-in hybrid",
    "plug-in hybrid": "plug-in hybrid",
    "flex": "flex",
}

# Lineas de la seccion de informacion que indican el tipo de titulo
TITLE_STATUS_LINES = {
    "titulo limpio": "clean",
    "clean title": "clean",
    "titulo reconstruido": "rebuilt",
    "rebuilt title": "rebuilt",
    "titulo de salvamento": "salvage",
    "titulo salvage": "salvage",
    "salvage title": "salvage",
}

# Frases en la descripcion (respaldo si la seccion de info no dice nada)
TITLE_STATUS_DESCRIPTION = [
    ("rebuilt title", "rebuilt"),
    ("rebuild title", "rebuilt"),
    ("titulo reconstruido", "rebuilt"),
    ("salvage title", "salvage"),
    ("titulo salvage", "salvage"),
    ("clean title", "clean"),
    ("titulo limpio", "clean"),
]

NO_DAMAGE_PHRASES = (
    "este vehiculo no tiene ningun dano ni problema importante",
    "this vehicle has no significant damage or problems",
)

KM_TO_MILES = 0.621371


# ============================================================
# UTILIDADES
# ============================================================

def fold(text):
    """Minusculas, sin acentos, sin apostrofes, espacios normalizados.

    Se usa SOLO para comparar; los valores que se devuelven conservan el
    texto original cuando importa (p. ej. la descripcion).
    """
    if not text:
        return ""

    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("'", "").replace("’", "")
    text = text.replace(" ", " ")

    return " ".join(text.lower().split())


def split_lines(text):
    """Lineas sin espacios sobrantes (conserva el texto original)."""
    if not text:
        return []

    return [line.strip() for line in str(text).replace(" ", " ").splitlines()]


def _index_of(folded_lines, targets, start=0):
    for index in range(start, len(folded_lines)):
        if folded_lines[index] in targets:
            return index
    return None


def _parse_int(number_text):
    digits = re.sub(r"[^\d]", "", number_text)
    return int(digits) if digits else None


# ============================================================
# EXTRACTORES
# ============================================================

def parse_mileage_line(line):
    """'144,000 millas' / 'Driven 144,000 miles' / '80,000 km' -> millas (int)."""
    folded = fold(line)

    match = re.fullmatch(
        r"(?:conducido\s+|driven\s+|recorrido\s+)?"
        r"([\d][\d,\.]*)\s*(millas|miles|mi|km|kilometros|kilometers)",
        folded,
    )

    if not match:
        return None

    value = _parse_int(match.group(1))

    if value is None:
        return None

    if match.group(2) in ("km", "kilometros", "kilometers"):
        value = int(round(value * KM_TO_MILES))

    return value if 0 < value < 1_000_000 else None


def parse_mileage_from_description(text):
    """Respaldo: '143k MI', '110,000 Miles', 'Mileage : 143k'."""
    folded = fold(text)

    match = re.search(
        r"(?<![\d.,])(\d{1,3}(?:[,.]\d{3})+|\d{1,3}(?:\.\d)?\s?k|\d{4,6})\s*"
        r"(?:miles|millas|mi)\b",
        folded,
    )

    if not match:
        match = re.search(
            r"(?:mileage|millaje)\s*[:\-]?\s*"
            r"(\d{1,3}(?:[,.]\d{3})+|\d{1,3}(?:\.\d)?\s?k|\d{4,6})",
            folded,
        )

    if not match:
        return None

    raw = match.group(1).replace(" ", "")

    if raw.endswith("k"):
        value = int(round(float(raw[:-1]) * 1000))
    else:
        value = _parse_int(raw)

    return value if value and 100 <= value < 1_000_000 else None


def parse_posted_days_ago(lines):
    """'Publicado hace 2 dias en ...' / 'Listed 3 weeks ago in ...' -> dias (int)."""
    for line in lines:
        folded = fold(line)

        if not (folded.startswith("publicado hace") or folded.startswith("listed ")):
            continue

        match = re.search(
            r"(?:hace\s+)?(un|una|a|an|\d+)\s+"
            r"(minuto|minutos|minute|minutes|hora|horas|hour|hours|"
            r"dia|dias|day|days|semana|semanas|week|weeks|mes|meses|month|months)",
            folded,
        )

        if not match:
            return None

        amount_text, unit = match.groups()
        amount = 1 if amount_text in ("un", "una", "a", "an") else int(amount_text)

        if unit.startswith(("minut", "hora", "hour")):
            return 0
        if unit.startswith(("dia", "day")):
            return amount
        if unit.startswith(("semana", "week")):
            return amount * 7
        if unit.startswith(("mes", "month")):
            return amount * 30

    return None


def parse_info_section(info_lines):
    """Interpreta las lineas de 'Informacion sobre este vehiculo'."""
    result = {
        "mileage": None,
        "transmission": None,
        "fuel_type": None,
        "exterior_color": None,
        "interior_color": None,
        "condition": None,
        "title_status": None,
        "owners": None,
        "no_damage_declared": False,
    }

    for line in info_lines:
        folded = fold(line)

        if not folded:
            continue

        mileage = parse_mileage_line(line)
        if mileage is not None and result["mileage"] is None:
            result["mileage"] = mileage
            continue

        if "transmision automatica" in folded or "automatic transmission" in folded:
            result["transmission"] = "automatic"
            continue

        if "transmision manual" in folded or "manual transmission" in folded:
            result["transmission"] = "manual"
            continue

        if folded.startswith("color del exterior") or folded.startswith("exterior color"):
            for part in line.split("·"):
                key, _, value = part.partition(":")
                key_folded = fold(key)
                value = value.strip() or None

                if "exterior" in key_folded:
                    result["exterior_color"] = value
                elif "interior" in key_folded:
                    result["interior_color"] = value
            continue

        if folded.startswith("tipo de combustible") or folded.startswith("fuel type"):
            value = fold(line.partition(":")[2])
            result["fuel_type"] = FUEL_MAP.get(value, value or None)
            continue

        if folded.startswith("estado:") or folded.startswith("condition:"):
            value = fold(line.partition(":")[2])
            result["condition"] = CONDITION_MAP.get(value, value or None)
            continue

        if folded in TITLE_STATUS_LINES:
            result["title_status"] = TITLE_STATUS_LINES[folded]
            continue

        owners = re.fullmatch(r"(\d+)\s+(propietarios?|owners?)", folded)
        if owners:
            result["owners"] = int(owners.group(1))
            continue

        if folded.rstrip(".") in NO_DAMAGE_PHRASES:
            result["no_damage_declared"] = True
            continue

    return result


def title_status_from_description(description):
    folded = fold(description)

    for phrase, status in TITLE_STATUS_DESCRIPTION:
        if re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", folded):
            return status

    return None


# ============================================================
# FUNCION PRINCIPAL
# ============================================================

def parse_detail_text(text):
    """Extrae datos estructurados del texto de la pagina de detalle.

    Devuelve un dict. Las claves que coinciden con columnas de la base
    (mileage, transmission, fuel_type, title_status, condition,
    description, detail_text) se pueden mezclar directamente en el anuncio.
    Los valores que no se encuentren quedan en None.
    """
    lines = split_lines(text)
    folded = [fold(line) for line in lines]

    info_start = _index_of(folded, INFO_HEADERS)
    desc_start = _index_of(folded, DESCRIPTION_HEADERS)

    # Fin de la parte del anuncio (antes de datos del vendedor / sugerencias)
    search_from = max(
        index for index in (info_start, desc_start, 0) if index is not None
    )
    listing_end = _index_of(folded, LISTING_END, search_from)
    if listing_end is None:
        listing_end = len(lines)

    # --- Seccion "Informacion sobre este vehiculo" ---
    if info_start is not None:
        info_end = desc_start if (desc_start and desc_start > info_start) else listing_end
        info = parse_info_section(lines[info_start + 1:info_end])
    else:
        info = parse_info_section([])

    # --- Descripcion del vendedor ---
    description = None
    if desc_start is not None:
        desc_lines = []

        for index in range(desc_start + 1, listing_end):
            if folded[index] in DESCRIPTION_END:
                break
            if folded[index].endswith(LOCATION_APPROX_SUFFIXES):
                break
            desc_lines.append(lines[index])

        description = "\n".join(desc_lines).strip() or None

    # --- Respaldos desde la descripcion ---
    mileage = info["mileage"]
    if mileage is None and description:
        mileage = parse_mileage_from_description(description)

    title_status = info["title_status"]
    if title_status is None and description:
        title_status = title_status_from_description(description)

    # --- Texto de respaldo: solo la parte del anuncio ---
    section_start = info_start if info_start is not None else (desc_start or 0)
    # Incluir titulo, precio y "Publicado hace..." si estan justo antes
    section_start = max(0, section_start - 4) if info_start is not None else section_start
    detail_text = "\n".join(
        line for line in lines[section_start:listing_end] if line
    ).strip() or None

    return {
        "mileage": mileage,
        "transmission": info["transmission"],
        "fuel_type": info["fuel_type"],
        "condition": info["condition"],
        "title_status": title_status,
        "description": description,
        "detail_text": detail_text,
        # Extras (todavia no se guardan en la base)
        "exterior_color": info["exterior_color"],
        "interior_color": info["interior_color"],
        "owners": info["owners"],
        "no_damage_declared": info["no_damage_declared"],
        "posted_days_ago": parse_posted_days_ago(lines[:listing_end]),
    }
