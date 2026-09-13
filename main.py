import json

from scraper import scrape_marketplace
from normalizer import normalize_listings
from filters import filter_listings
from database import (
    create_tables,
    save_listings,
)

RAW_FILE = "raw_listings.json"


def save_raw_listings(listings):
    with open(RAW_FILE, "w", encoding="utf-8") as file:
        json.dump(listings, file, indent=4, ensure_ascii=False)


def main():
    print()
    print("=" * 70)
    print("CAR DEAL FINDER")
    print("=" * 70)

    print("\nPreparing database...")
    create_tables()

    print("\nStarting Facebook Marketplace scraper...")
    raw_listings = scrape_marketplace()
    print("\nRaw listings:", len(raw_listings))
    save_raw_listings(raw_listings)

    print("\nNormalizing listings...")
    normalized = normalize_listings(raw_listings)
    print("Normalized:", len(normalized))

    print("\nApplying vehicle / price filters...")
    filtered = filter_listings(normalized)
    print("Accepted:", len(filtered))

    print("\nSaving listings to PostgreSQL...")
    saved = save_listings(filtered)

    print()
    print("=" * 70)
    print("FINAL RESULTS")
    print("=" * 70)
    print("Raw Marketplace listings:", len(raw_listings))
    print("Normalized listings:", len(normalized))
    print("Target listings:", len(filtered))
    print("Database saves:", saved)
    print("=" * 70)

    for index, car in enumerate(filtered, start=1):
        print(f"\nCAR #{index}")
        print("Title:", car.get("title_clean"))
        print("Brand:", car.get("brand"))
        print("Model:", car.get("model"))
        print("Year:", car.get("year"))
        print("Mileage:", car.get("mileage"))
        print("Price (USD Integer):", car.get("price"))
        print("Date Extracted:", car.get("date_extracted"))
        print("Location:", car.get("location"))
        print("Freshness:", car.get("freshness"))
        print("URL:", car.get("url"))


if __name__ == "__main__":
    main()