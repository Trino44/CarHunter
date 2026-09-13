import os
from dotenv import load_dotenv

load_dotenv()

# Database environment
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "car_deals")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")

# FB URLs specific for Lebanese Marketplace
FACEBOOK_BASE_URL = "https://www.facebook.com"

BEIRUT_LOCATION_ID = os.getenv(
    "BEIRUT_LOCATION_ID",
    "100246723350243",
)

VEHICLE_CATEGORY_ID = os.getenv(
    "VEHICLE_CATEGORY_ID",
    "546583916084032",
)

AUTH_STATE_FILE = os.getenv(
    "AUTH_STATE_FILE",
    "auth_state.json",
)

# Scraper settings
HEADLESS = os.getenv("HEADLESS", "false").lower() == "true"
SCRAPE_TIMEOUT = int(os.getenv("SCRAPE_TIMEOUT", "60000"))
REQUEST_DELAY = float(os.getenv("REQUEST_DELAY", "2"))
SCROLL_COUNT = int(os.getenv("SCROLL_COUNT", "15"))
SCROLL_DISTANCE = int(os.getenv("SCROLL_DISTANCE", "3500"))
SCROLL_DELAY = float(os.getenv("SCROLL_DELAY", "2.5"))

# Vehicle filter
TARGET_BRANDS = {
    "mercedes",
    "bmw",
    "honda",
    "toyota",
    "nissan",
    "infiniti",
    "mitsubishi",
    "subaru",
}

# Price filter limits (in USD integer values)
MIN_PRICE = int(os.getenv("MIN_PRICE", "1000"))
MAX_PRICE = int(os.getenv("MAX_PRICE", "7000"))

LISTINGS_TABLE = "listings"