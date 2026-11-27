import re
from datetime import datetime


# ============================================================
# BRAND ALIASES
# ============================================================

BRAND_ALIASES = {
    "mercedes": [
        "mercedes",
        "mercedes-benz",
        "mercedes benz",
        "benz",
    ],

    "bmw": [
        "bmw",
    ],

    "honda": [
        "honda",
    ],

    "toyota": [
        "toyota",
    ],

    "nissan": [
        "nissan",
    ],

    "infiniti": [
        "infiniti",
        "infinity",
    ],

    "mitsubishi": [
        "mitsubishi",
    ],

    "subaru": [
        "subaru",
    ],

    # --- Marcas comunes en EE. UU. ---
    "ford": ["ford"],
    "chevrolet": ["chevrolet", "chevy"],
    "gmc": ["gmc"],
    "buick": ["buick"],
    "cadillac": ["cadillac"],
    "dodge": ["dodge"],
    "ram": ["ram"],
    "jeep": ["jeep"],
    "chrysler": ["chrysler"],
    "lincoln": ["lincoln"],
    "mercury": ["mercury"],
    "pontiac": ["pontiac"],
    "saturn": ["saturn"],
    "hyundai": ["hyundai"],
    "genesis": ["genesis"],
    "kia": ["kia"],
    "mazda": ["mazda"],
    "volkswagen": ["volkswagen", "vw"],
    "volvo": ["volvo"],
    "acura": ["acura"],
    "lexus": ["lexus"],
    "scion": ["scion"],
    "audi": ["audi"],
    "land rover": ["land rover", "range rover"],
    "porsche": ["porsche"],
    "tesla": ["tesla"],
    "fiat": ["fiat"],
    "mini": ["mini cooper", "mini"],
}


# ============================================================
# MODEL ALIASES
# ============================================================

MODEL_ALIASES = {

    "toyota": {
        "4runner": [
            "4runner",
            "4 runner",
        ],
        "corolla": [
            "corolla",
        ],
        "camry": [
            "camry",
        ],
        "rav4": [
            "rav4",
            "rav 4",
        ],
        "land cruiser": [
            "land cruiser",
            "landcruiser",
        ],
        "prado": [
            "prado",
        ],
        "yaris": [
            "yaris",
        ],
    },

    "nissan": {
        "pathfinder": [
            "pathfinder",
        ],
        "maxima": [
            "maxima",
        ],
        "patrol": [
            "patrol",
        ],
        "altima": [
            "altima",
        ],
        "xterra": [
            "xterra",
        ],
        "sentra": [
            "sentra",
        ],
    },

    "infiniti": {
        "g37": [
            "g37",
        ],
        "g35": [
            "g35",
        ],
        "q50": [
            "q50",
        ],
        "q60": [
            "q60",
        ],
        "fx35": [
            "fx35",
        ],
        "fx37": [
            "fx37",
        ],
        "fx50": [
            "fx50",
        ],
        "qx50": [
            "qx50",
        ],
        "qx56": [
            "qx56",
        ],
    },

    "honda": {
        "civic": [
            "civic",
        ],
        "accord": [
            "accord",
        ],
        "cr-v": [
            "cr-v",
            "crv",
        ],
        "pilot": [
            "pilot",
        ],
        "hr-v": ["hr-v", "hrv"],
    },

    "mitsubishi": {
        "outlander": [
            "outlander",
        ],
        "pajero": [
            "pajero",
        ],
        "lancer": [
            "lancer",
        ],
        "eclipse": [
            "eclipse",
        ],
    },

    "subaru": {
        "forester": [
            "forester",
        ],
        "outback": [
            "outback",
        ],
        "impreza": [
            "impreza",
        ],
        "wrx": [
            "wrx",
        ],
    },

    "mercedes": {
        "c-class": [
            "c class",
            "c-class",
            "c180",
            "c200",
            "c220",
            "c230",
            "c240",
            "c250",
            "c280",
            "c300",
        ],
        "e-class": [
            "e class",
            "e-class",
            "e200",
            "e220",
            "e230",
            "e240",
            "e250",
            "e280",
            "e300",
            "e320",
            "e350",
            "e400",
            "e500",
        ],
        "s-class": [
            "s class",
            "s-class",
            "s320",
            "s350",
            "s400",
            "s500",
            "s550",
        ],
        "gl-class": [
            "gl",
            "gl350",
            "gl450",
            "gl500",
        ],
        "ml-class": [
            "ml",
            "ml250",
            "ml320",
            "ml350",
            "ml500",
        ],
        "g-class": [
            "g class",
            "g-class",
            "g500",
            "g550",
        ],
    },

    "bmw": {
        "1-series": [
            "116",
            "118",
            "120",
            "1 series",
            "1-series",
        ],
        "3-series": [
            "316",
            "318",
            "320",
            "323",
            "325",
            "328",
            "330",
            "3 series",
            "3-series",
        ],
        "5-series": [
            "520",
            "523",
            "525",
            "528",
            "530",
            "535",
            "540",
            "5 series",
            "5-series",
        ],
        "7-series": [
            "730",
            "735",
            "740",
            "745",
            "750",
            "760",
            "7 series",
            "7-series",
        ],
        "x3": [
            "x3",
        ],
        "x5": [
            "x5",
        ],
        "x6": [
            "x6",
        ],
    },

    # --- Modelos de marcas de EE. UU. ---
    "ford": {
        "f-150": ["f-150", "f150", "f 150"],
        "f-250": ["f-250", "f250", "f 250"],
        "f-350": ["f-350", "f350", "f 350"],
    },

    "jeep": {
        "grand cherokee": ["grand cherokee"],
    },

    "dodge": {
        "grand caravan": ["grand caravan"],
    },

    "chrysler": {
        "town & country": ["town & country", "town and country"],
    },

    "land rover": {
        "range rover sport": ["range rover sport"],
        "range rover evoque": ["range rover evoque", "evoque"],
        "range rover": ["range rover"],
        "discovery sport": ["discovery sport"],
    },

    "mazda": {
        "mx-5": ["mx-5", "mx5", "miata"],
        "cx-5": ["cx-5", "cx5"],
        "cx-9": ["cx-9", "cx9"],
        "cx-30": ["cx-30", "cx30"],
    },

    "hyundai": {
        "santa fe": ["santa fe"],
    },

    "gmc": {
        "yukon xl": ["yukon xl"],
    },
}


# ============================================================
# TEXT
# ============================================================

def normalize_text(value):
    if not value:
        return ""

    value = str(value)

    value = value.replace(
        "\xa0",
        " ",
    )

    value = re.sub(
        r"\s+",
        " ",
        value,
    )

    return value.strip()


# ============================================================
# TITLE
# ============================================================

def clean_title(title):

    title = normalize_text(title)

    if not title:
        return None

    title = re.sub(
        r"^[•*\-]+\s*",
        "",
        title,
    )

    title = title.replace(
        "+",
        " ",
    )

    title = re.sub(
        r"\s+",
        " ",
        title,
    )

    return title.strip()


# ============================================================
# BRAND
# ============================================================

def extract_brand(
    title,
    existing_brand=None,
):

    if existing_brand:
        existing = normalize_text(
            existing_brand
        ).lower()

        for brand, aliases in BRAND_ALIASES.items():

            if existing == brand:
                return brand

            if existing in [
                alias.lower()
                for alias in aliases
            ]:
                return brand

    text = normalize_text(
        title
    ).lower()

    for brand, aliases in BRAND_ALIASES.items():

        for alias in aliases:

            pattern = (
                r"(?<![a-z0-9])"
                + re.escape(alias.lower())
                + r"(?![a-z0-9])"
            )

            if re.search(
                pattern,
                text,
            ):
                return brand

    return None


# ============================================================
# YEAR
# ============================================================

def extract_year(title):

    text = normalize_text(title)

    matches = re.findall(
        r"\b(19\d{2}|20\d{2})\b",
        text,
    )

    current_year = datetime.now().year

    for value in matches:

        year = int(value)

        if 1980 <= year <= current_year + 1:
            return year

    return None


# ============================================================
# MODEL
# ============================================================

def extract_model(
    title,
    brand,
    existing_model=None,
):

    if existing_model:

        existing_model = normalize_text(
            existing_model
        )

        if existing_model:
            return existing_model.lower()

    if not brand:
        return None

    text = normalize_text(
        title
    ).lower()

    models = MODEL_ALIASES.get(
        brand,
        {},
    )

    ordered_models = sorted(
        models.items(),
        key=lambda item: max(
            len(alias)
            for alias in item[1]
        ),
        reverse=True,
    )

    for canonical, aliases in ordered_models:

        for alias in aliases:

            pattern = (
                r"(?<![a-z0-9])"
                + re.escape(alias.lower())
                + r"(?![a-z0-9])"
            )

            if re.search(
                pattern,
                text,
            ):
                return canonical

    # BMW numeric fallback
    if brand == "bmw":

        match = re.search(
            r"\b([1-8]\d{2}[a-z]?)\b",
            text,
        )

        if match:
            return match.group(1).lower()

    # Infiniti fallback
    if brand == "infiniti":

        match = re.search(
            r"\b(g|q|fx|qx)\s*[- ]?(\d{2})\b",
            text,
        )

        if match:

            return (
                match.group(1)
                + match.group(2)
            ).lower()

    # Fallback generico (EE. UU.): la palabra que sigue a la marca en el titulo.
    # "2016 ford explorer" -> "explorer"
    brand_words = sorted(
        set(list(BRAND_ALIASES.get(brand, [])) + [brand]),
        key=len,
        reverse=True,
    )

    for alias in brand_words:

        match = re.search(
            r"(?<![a-z0-9])"
            + re.escape(alias.lower())
            + r"\s+([a-z0-9][a-z0-9\-]*)",
            text,
        )

        if match:

            word = match.group(1)

            if not re.fullmatch(r"(19|20)\d{2}", word):
                return word

    return None


# ============================================================
# TRIM
# ============================================================

COMMON_TRIMS = [
    "amg",
    "m sport",
    "limited",
    "premium",
    "platinum",
    "touring",
    "sport",
    "sr",
    "se",
    "sel",
    "le",
    "xle",
    "lx",
    "ex",
    "ex-l",
    "type r",
    "si",
]


def extract_trim(title):

    text = normalize_text(
        title
    ).lower()

    for trim in COMMON_TRIMS:

        pattern = (
            r"(?<![a-z0-9])"
            + re.escape(trim)
            + r"(?![a-z0-9])"
        )

        if re.search(
            pattern,
            text,
        ):
            return trim

    return None


# ============================================================
# MILEAGE
# ============================================================

def extract_mileage(
    title,
    body_text=None,
):

    combined = normalize_text(
        f"{title or ''} "
        f"{body_text or ''}"
    )

    patterns = [

        r"\b(?:odo|odometer)"
        r"\s*[:\-]?\s*([\d,.]+)"
        r"\s*(?:km|kms|kilometers?|miles?|mi)?",

        r"\b([\d,.]+)\s*"
        r"(?:km|kms|kilometers?|kilometres?)\b",

        r"\b([\d,.]+)\s*"
        r"(?:miles?|mi)\b",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            combined,
            re.IGNORECASE,
        )

        if not match:
            continue

        raw = re.sub(
            r"[^\d]",
            "",
            match.group(1),
        )

        if not raw:
            continue

        mileage = int(raw)

        if 100 <= mileage <= 2_000_000:
            return mileage

    return None


# ============================================================
# LOCATION
# ============================================================

LOCATION_ALIASES = {
    "Beirut": [
        "beirut",
    ],
    "Baabda": [
        "baabda",
    ],
    "Tripoli": [
        "tripoli",
    ],
    "Jounieh": [
        "jounieh",
    ],
    "Jbeil": [
        "jbeil",
        "byblos",
    ],
    "Batroun": [
        "batroun",
    ],
    "Zahle": [
        "zahle",
        "zahleh",
    ],
    "Baalbek": [
        "baalbek",
    ],
    "Sidon": [
        "sidon",
        "saida",
    ],
    "Tyre": [
        "tyre",
        "sour",
    ],
    "Aley": [
        "aley",
    ],
    "Metn": [
        "metn",
    ],
    "Keserwan": [
        "keserwan",
    ],
}


def extract_location(
    title,
    body_text=None,
):

    combined = normalize_text(
        f"{title or ''} "
        f"{body_text or ''}"
    ).lower()

    ordered = []

    for canonical, aliases in LOCATION_ALIASES.items():

        for alias in aliases:

            ordered.append(
                (
                    len(alias),
                    canonical,
                    alias,
                )
            )

    ordered.sort(
        reverse=True
    )

    for _, canonical, alias in ordered:

        if alias.lower() in combined:
            return canonical

    return None


# ============================================================
# FRESHNESS
# ============================================================

def extract_freshness(
    body_text=None,
):

    text = normalize_text(
        body_text
    )

    if not text:
        return None

    patterns = [
        r"\bjust listed\b",
        r"\bnewly listed\b",
        r"\brecently listed\b",
        r"\blisted today\b",
        r"\b\d+\s+minutes?\s+ago\b",
        r"\b\d+\s+hours?\s+ago\b",
        r"\b\d+\s+days?\s+ago\b",
        r"\btoday\b",
        r"\byesterday\b",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            text,
            re.IGNORECASE,
        )

        if match:
            return match.group(0)

    return None


# ============================================================
# FACEBOOK ITEM ID
# ============================================================

def extract_item_id(url):

    if not url:
        return None

    match = re.search(
        r"/marketplace/item/(\d+)",
        str(url),
    )

    if match:
        return match.group(1)

    return None


# ============================================================
# MAIN NORMALIZER
# ============================================================

def normalize_listing(listing):

    title = clean_title(
        listing.get(
            "title_raw"
        )
        or listing.get(
            "title"
        )
    )

    body_text = normalize_text(
        listing.get(
            "body_text"
        )
        or listing.get(
            "raw_text"
        )
    )

    url = listing.get(
        "url"
    )

    brand = extract_brand(
        title,
        listing.get(
            "brand"
        ),
    )

    model = extract_model(
        title,
        brand,
        listing.get(
            "model"
        ),
    )

    year = (
        listing.get("year")
        or extract_year(title)
    )

    mileage = (
        listing.get("mileage")
        or extract_mileage(
            title,
            body_text,
        )
    )

    location = (
        listing.get("location")
        or extract_location(
            title,
            body_text,
        )
    )

    freshness = (
        listing.get("freshness")
        or extract_freshness(
            body_text,
        )
    )

    item_id = (
        listing.get(
            "facebook_item_id"
        )
        or extract_item_id(url)
    )

    return {
        **listing,

        "facebook_item_id": item_id,

        "url": url,

        "title_raw": title,
        "title_clean": title,

        "brand": brand,
        "model": model,

        "trim": (
            listing.get("trim")
            or extract_trim(title)
        ),

        "year": year,
        "mileage": mileage,

        "location": location,

        "freshness": freshness,
    }


def normalize_listings(listings):

    normalized = []

    for listing in listings:

        try:

            result = normalize_listing(
                listing
            )

            normalized.append(
                result
            )

        except Exception as exc:

            print(
                "Normalization error:",
                exc,
            )

    return normalized