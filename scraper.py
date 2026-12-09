
import os
import re
import time
from datetime import datetime, timezone

from playwright.sync_api import (
    sync_playwright,
    TimeoutError as PlaywrightTimeoutError,
)

from config import (
    FACEBOOK_BASE_URL,
    MARKETPLACE_LOCATION,
    VEHICLE_CATEGORY_ID,
    AUTH_STATE_FILE,
    HEADLESS,
    SCRAPE_TIMEOUT,
    SCROLL_COUNT,
    SCROLL_DISTANCE,
    SCROLL_DELAY,
)


# ============================================================
# FACEBOOK MARKETPLACE URL
# ============================================================

class FacebookBlockedError(RuntimeError):
    """Facebook redirigio a login/checkpoint: la sesion no sirve o hay bloqueo."""


URL_MODES = ("search", "category")


def build_marketplace_url(location, mode="search", min_price=None, max_price=None):
    """URL de vehiculos de Marketplace para un slug de ciudad (ej. "elpaso").

    mode "search":   /marketplace/<slug>/search?query=Vehicles... (EE. UU.; ignora precios)
    mode "category": /marketplace/<slug>/vehicles[?minPrice=..&maxPrice=..]
                     (vista de categoria: casi solo anuncios locales)
    """
    if mode == "category":
        url = f"{FACEBOOK_BASE_URL}/marketplace/{location}/vehicles"
        params = []
        if min_price is not None:
            params.append(f"minPrice={int(min_price)}")
        if max_price is not None:
            params.append(f"maxPrice={int(max_price)}")
        return url + ("?" + "&".join(params) if params else "")

    if mode != "search":
        raise ValueError(f"url_mode desconocido: {mode!r} (usa {' o '.join(URL_MODES)})")

    return (
        f"{FACEBOOK_BASE_URL}"
        f"/marketplace/"
        f"{location}"
        f"/search"
        f"?query=Vehicles"
        f"&category_id={VEHICLE_CATEGORY_ID}"
        f"&exact=false"
    )


# URL de la ubicacion por defecto (la usa debug_cards.py)
MARKETPLACE_URL = build_marketplace_url(MARKETPLACE_LOCATION)


# ============================================================
# HELPERS
# ============================================================

def normalize_url(href):
    if not href:
        return None

    if href.startswith("/"):
        href = FACEBOOK_BASE_URL.rstrip("/") + href

    href = href.split("?")[0]
    return href.rstrip("/")


def extract_item_id(url):
    if not url:
        return None

    match = re.search(
        r"/marketplace/item/(\d+)",
        url,
    )

    return match.group(1) if match else None


def clean_lines(text):
    if not text:
        return []

    return [
        line.strip()
        for line in text.split("\n")
        if line.strip()
    ]


def parse_price_to_int(raw_price_str):
    """Convert US price strings like '$6,700' to integer USD."""
    if not raw_price_str:
        return None

    text = str(raw_price_str).strip().lower()

    if "free" in text:
        return 0

    digits = re.sub(r"[^\d]", "", text)

    return int(digits) if digits else None


def is_price_string(text):
    """Detect whether a string is a price label rather than a title.

    Acepta formatos de EE. UU.: "US$4,800", "$4,800", "USD 4800", "4800",
    de Mexico: "MX$240,000", "MXN 240000", y "Free"/"Gratis".
    """
    if not text:
        return True

    clean = text.strip().upper()

    if clean in {"FREE", "GRATIS"}:
        return True

    return bool(
        re.match(
            r"^(?:USD|US\$|MXN|MX\$|\$)?\s*[\d,.]+$",
            clean,
        )
    )


# Precio: "US$9,500", "$9,500", "USD$9,500", "US$ 9,500.00", "MX$240,000", "MXN$240,000"
ARIA_PRICE_RE = re.compile(
    r"(?:USD|US|MXN|MX)?\s?\$\s?\d+(?:,\d{3})*(?:\.\d+)?",
    re.IGNORECASE,
)

# "Free"/"Gratis" solo cuando es un segmento completo entre comas
ARIA_FREE_RE = re.compile(
    r"(?:^|,)\s*(free|gratis)\s*(?=,|$)",
    re.IGNORECASE,
)

# Ultimo segmento: "<palabra en cualquier idioma> <digitos>"
# (listing / publicación / anuncio ...)
ARIA_ID_RE = re.compile(
    r",\s*[^\d,]*?(\d+)\s*$",
)


def extract_aria_metadata(link):
    """Parse the card aria-label.

    Formato observado en El Paso (interfaz en espanol):
      "<titulo>, US$<precio>[, reducido de US$<original>], <ciudad>, <estado>, publicación <id>"
    Independiente del idioma de la palabra final.
    Devuelve None si el aria no existe o no tiene id y precio.
    """
    try:
        aria = link.get_attribute("aria-label")
    except Exception:
        aria = None

    if not aria:
        return None

    aria = aria.strip()

    id_match = ARIA_ID_RE.search(aria)

    if not id_match:
        return None

    item_id = id_match.group(1)

    before_id = aria[:id_match.start()].strip()

    price_match = ARIA_PRICE_RE.search(before_id)

    if price_match:
        price = price_match.group(0).strip()
        price_start = price_match.start()
        price_end = price_match.end()
    else:
        free_match = ARIA_FREE_RE.search(before_id)

        if not free_match:
            return None

        price = free_match.group(1).strip()
        price_start = free_match.start(1)
        price_end = free_match.end(1)

    title_part = (
        before_id[:price_start]
        .rstrip(" ,")
        .strip()
    )

    title = title_part if title_part else None

    # Quitar el prefijo de Facebook "Just listed, " / "Newly listed, "
    title = re.sub(r"^(just listed|newly listed)\s*,\s*", "", title, flags=re.IGNORECASE) if title else title
    title = title if title else None

    rest = before_id[price_end:]

    # Precio original en anuncios rebajados ("reducido de US$10,000")
    original_match = ARIA_PRICE_RE.search(rest)

    original_price = (
        original_match.group(0).strip()
        if original_match
        else None
    )

    # Quitar el segmento del precio original para dejar solo la ubicacion
    location_part = re.sub(
        r",?\s*[^,$]*\$\s?\d+(?:,\d{3})*(?:\.\d+)?",
        "",
        rest,
    ).strip(" ,")

    location = location_part if location_part else None

    return {
        "title": title,
        "price": price,
        "original_price": original_price,
        "location": location,
        "facebook_item_id": item_id,
    }


def find_price(lines):
    for line in lines:
        upper = line.upper()

        if "$" in line or "USD" in upper:
            if re.search(r"\d", line):
                return line

    return None


def find_title(lines, price_raw):
    for line in lines:
        if is_price_string(line):
            continue

        upper = line.upper()

        if upper in {
            "JUST LISTED",
            "NEWLY LISTED",
            "RECIÉN PUBLICADO",
            "RECIEN PUBLICADO",
            "CREATE NEW LISTING",
            "VEHICLES",
            "VEHICLE",
        }:
            continue

        # Millaje: "123K miles", "123,000 mi", "45 km", "80K millas"
        if re.search(
            r"^[\d,.]+\s*K?\s*(KM|KMS|MILES|MI|MILLAS)$",
            upper,
        ):
            continue

        if len(line) >= 3:
            return line

    return None


def extract_images(link):
    images = []

    try:
        imgs = link.locator("img")

        for i in range(min(imgs.count(), 10)):
            try:
                src = imgs.nth(i).get_attribute("src")

                if src and src not in images:
                    images.append(src)

            except Exception:
                continue

    except Exception:
        pass

    return images


def extract_listing_from_link(link, detail_page=None):
    href = normalize_url(
        link.get_attribute("href")
    )

    if not href or "/marketplace/item/" not in href:
        return None

    item_id = extract_item_id(href)

    if not item_id:
        return None

    aria_data = extract_aria_metadata(link)

    try:
        text = link.inner_text(
            timeout=5000
        ).strip()

    except Exception:
        text = ""

    lines = clean_lines(text)

    raw_price = (
        aria_data.get("price")
        if aria_data
        else None
    )

    if not raw_price:
        raw_price = find_price(lines)

    price_int = parse_price_to_int(
        raw_price
    )

    if price_int is None:
        return None

    location = (
        aria_data.get("location")
        if aria_data
        else None
    )

    title = (
        aria_data.get("title")
        if aria_data
        else None
    )

    if not title:
        title = find_title(
            lines,
            raw_price,
        )

    if title and is_price_string(title):
        title = None

    return {
        "facebook_item_id": item_id,
        "url": href,
        "title": title,
        "title_raw": title,
        "price": price_int,
        "currency": (
            "MXN"
            if str(raw_price).strip().upper().startswith("MX")
            else "USD"
        ),
        "original_price": (
            parse_price_to_int(aria_data["original_price"])
            if aria_data and aria_data.get("original_price")
            else None
        ),
        "location": location,
        "freshness": None,
        "image_urls": extract_images(link),
        "body_text": text,
        "scraped_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


# ============================================================
# FACEBOOK SESSION
# ============================================================

def check_login(page):
    url = page.url.lower()

    return (
        "login" not in url
        and "checkpoint" not in url
    )


def print_page_status(page):
    print(
        "\n"
        + "=" * 70
        + "\nFACEBOOK MARKETPLACE STATUS\n"
        + "=" * 70
    )

    print("Current URL:", page.url)


# ============================================================
# SORT LISTINGS
# ============================================================

def try_newest_sort(page):
    print(
        "\nTrying to select newest listings..."
    )

    candidates = [
        "Sort by",
        "Date listed",
        "Newest",
        "Newly listed",
    ]

    for text in candidates:
        try:
            locator = page.get_by_text(
                text,
                exact=True,
            )

            if locator.count() > 0:
                locator.first.click(
                    timeout=3000
                )

                time.sleep(1)

        except Exception:
            continue

    newest_candidates = [
        "Newest",
        "Date listed: Newest",
        "Newly listed",
        "Today",
    ]

    for text in newest_candidates:
        try:
            locator = page.get_by_text(
                text,
                exact=True,
            )

            if locator.count():
                locator.first.click(
                    timeout=3000
                )

                print(
                    "Newest option selected:",
                    text,
                )

                time.sleep(3)

                return True

        except Exception:
            continue

    return False


# ============================================================
# MAIN SCRAPER
# ============================================================

def scrape_marketplace(location=MARKETPLACE_LOCATION, mode="search",
                       min_price=None, max_price=None):
    if not location:
        raise RuntimeError(
            "MARKETPLACE_LOCATION is missing. "
            "Configure a US Marketplace location in .env."
        )

    marketplace_url = build_marketplace_url(
        location, mode=mode, min_price=min_price, max_price=max_price
    )

    if not os.path.exists(AUTH_STATE_FILE):
        raise RuntimeError(
            f"Session file missing: {AUTH_STATE_FILE}"
        )

    print(
        "\nCarHunter - US Marketplace Search"
    )

    print(
        "Target location:",
        location,
    )

    print(
        "Marketplace URL:",
        marketplace_url,
    )

    listings = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=HEADLESS
        )

        context = browser.new_context(
            storage_state=AUTH_STATE_FILE,
            viewport={
                "width": 1440,
                "height": 900,
            },
            locale="en-US",
            timezone_id="America/Denver",
        )

        page = context.new_page()

        page.goto(
            marketplace_url,
            wait_until="domcontentloaded",
            timeout=SCRAPE_TIMEOUT,
        )

        time.sleep(5)

        print_page_status(page)

        if not check_login(page):
            blocked_url = page.url
            browser.close()

            raise FacebookBlockedError(
                "Facebook redirigio a login/checkpoint "
                f"al abrir '{location}' ({blocked_url}). "
                "Renueva la sesion con: python create_session.py"
            )

        try_newest_sort(page)

        last_count = 0
        unchanged = 0

        for i in range(SCROLL_COUNT):
            print(
                f"Scrolling Marketplace "
                f"{i + 1}/{SCROLL_COUNT}..."
            )

            page.mouse.wheel(
                0,
                SCROLL_DISTANCE,
            )

            time.sleep(SCROLL_DELAY)

            try:
                count = page.locator(
                    'a[href*="/marketplace/item/"]'
                ).count()

            except Exception:
                count = 0

            if count == last_count:
                unchanged += 1
            else:
                unchanged = 0

            last_count = count

            if unchanged >= 3:
                print(
                    "No new listings detected. "
                    "Stopping scroll."
                )

                break

        links = page.locator(
            'a[href*="/marketplace/item/"]'
        )

        count = links.count()

        print(
            f"\nFound {count} Marketplace item links."
        )

        seen_ids = set()

        for i in range(count):
            try:
                link = links.nth(i)

                href = normalize_url(
                    link.get_attribute("href")
                )

                item_id = extract_item_id(
                    href
                )

                if (
                    not item_id
                    or item_id in seen_ids
                ):
                    continue

                seen_ids.add(item_id)

                listing = extract_listing_from_link(
                    link
                )

                if listing:
                    listing["search_location"] = location
                    listings.append(listing)

            except Exception as exc:
                print(
                    f"Error reading card {i}: {exc}"
                )

        browser.close()

    print(
        f"\nExtracted {len(listings)} listings."
    )

    return listings
