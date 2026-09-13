import re
from datetime import date

from config import (
    TARGET_BRANDS,
    MIN_PRICE,
    MAX_PRICE,
)


def extract_int_price(text):
    """
    Extracts integer values from price strings or returns integer as-is
    if already parsed upstream.
    """
    if text is None:
        return None

    if isinstance(text, (int, float)):
        val = int(text)
        return val if val >= 0 else None

    text_str = str(text).strip()
    if "free" in text_str.lower():
        return 0

    match = re.search(r"\d[\d,.]*", text_str)
    if not match:
        return None

    num_str = match.group(0)
    num_str = re.sub(r"\.00$", "", num_str)
    num_str = re.sub(r"[\s,.]", "", num_str)

    try:
        val = int(num_str)
        return val if val >= 0 else None
    except ValueError:
        return None


def valid_brand(listing):
    """Checks if the listing has a brand matching configured TARGET_BRANDS."""
    brand = listing.get("brand")
    if not brand:
        return False

    target_brands_lower = {b.lower().strip() for b in TARGET_BRANDS}
    return brand.lower().strip() in target_brands_lower


def valid_price(listing):
    """
    Validates whether the price falls within MIN_PRICE and MAX_PRICE.
    Handles fallbacks if raw price was misplaced into title fields.
    """
    raw_price = listing.get("price")
    title_raw = (
        listing.get("title_clean")
        or listing.get("title_raw")
        or listing.get("title")
        or ""
    )

    price_int = extract_int_price(raw_price)

    # Fallback check if price string leaked into the title column
    if price_int is None and title_raw:
        price_int = extract_int_price(title_raw)

    if price_int is None:
        return False

    # Store normalized integer price back into record
    listing["price"] = price_int

    return MIN_PRICE <= price_int <= MAX_PRICE


def valid_vehicle(listing):
    """
    Validates that the listing represents a vehicle based on brand
    or vehicle-related keywords in the title.
    """
    if valid_brand(listing):
        return True

    title = (
        listing.get("title_clean")
        or listing.get("title_raw")
        or listing.get("title")
        or ""
    ).lower()

    vehicle_words = [
        "car", "sedan", "suv", "coupe", "wagon",
        "hatchback", "pickup", "truck", "van", "4x4", "4wd", "awd"
    ]

    return any(word in title for word in vehicle_words)


def filter_listing(listing):
    """Applies quality criteria and URL validation to a single listing."""
    if not valid_price(listing):
        return False

    if not valid_vehicle(listing):
        return False

    url = listing.get("url")
    if not url or "/marketplace/item/" not in url:
        return False

    listing["date_extracted"] = date.today().isoformat()
    return True


def filter_listings(listings):
    """Filters a list of listing dictionaries and logs individual record errors."""
    results = []
    for listing in listings:
        try:
            if filter_listing(listing):
                results.append(listing)
        except Exception as exc:
            item_id = listing.get("facebook_item_id", "Unknown ID")
            print(f"Filter error on item {item_id}: {exc}")

    return results