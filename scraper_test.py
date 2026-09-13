from scraper import scrape_marketplace


if __name__ == "__main__":
    print()
    print("=" * 70)
    print("FACEBOOK MARKETPLACE SCRAPER TEST")
    print("=" * 70)

    listings = scrape_marketplace()

    print()
    print("=" * 70)
    print(f"TEST RESULT: {len(listings)} LISTINGS")
    print("=" * 70)

    for i, listing in enumerate(listings, start=1):
        print()
        print(f"LISTING #{i}")

        print(
            "Title:",
            listing.get("title")
        )

        print(
            "Price:",
            listing.get("price")
        )

        print(
            "Facebook ID:",
            listing.get("facebook_item_id")
        )

        print(
            "URL:",
            listing.get("url")
        )