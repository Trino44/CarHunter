
import os
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# DATABASE
# ============================================================

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "car_deals")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")


# ============================================================
# FACEBOOK MARKETPLACE - UNITED STATES
# ============================================================

FACEBOOK_BASE_URL = "https://www.facebook.com"

# Facebook Marketplace location slug
# Example: https://www.facebook.com/marketplace/elpaso
MARKETPLACE_LOCATION = os.getenv(
    "MARKETPLACE_LOCATION",
    "elpaso",
)

VEHICLE_CATEGORY_ID = os.getenv(
    "VEHICLE_CATEGORY_ID",
    "546583916084032",
)


# ============================================================
# FACEBOOK SESSION
# ============================================================

AUTH_STATE_FILE = os.getenv(
    "AUTH_STATE_FILE",
    "auth_state.json",
)


# ============================================================
# SCRAPER SETTINGS
# ============================================================

HEADLESS = os.getenv(
    "HEADLESS",
    "false",
).lower() == "true"

SCRAPE_TIMEOUT = int(
    os.getenv("SCRAPE_TIMEOUT", "60000")
)

REQUEST_DELAY = float(
    os.getenv("REQUEST_DELAY", "2")
)

SCROLL_COUNT = int(
    os.getenv("SCROLL_COUNT", "15")
)

SCROLL_DISTANCE = int(
    os.getenv("SCROLL_DISTANCE", "3500")
)

SCROLL_DELAY = float(
    os.getenv("SCROLL_DELAY", "2.5")
)


# ============================================================
# VEHICLE FILTERS
# ============================================================

# Lista blanca de marcas.
# Vacio = se aceptan TODAS las marcas (recomendado mientras exploramos el mercado).
# Para limitar, agrega marcas en minusculas, ej: {"toyota", "honda", "nissan"}
TARGET_BRANDS = set()


# ============================================================
# PRICE FILTER - USD
# ============================================================

MIN_PRICE = int(
    os.getenv("MIN_PRICE", "1000")
)

MAX_PRICE = int(
    os.getenv("MAX_PRICE", "7000")
)


# ============================================================
# DATABASE TABLE
# ============================================================

LISTINGS_TABLE = "listings"
