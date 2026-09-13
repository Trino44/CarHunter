from bs4 import BeautifulSoup
from urllib.parse import urljoin

import re




def clean_text(value):
    if not value:
        return None

    return re.sub(
        r"\s+",
        " ",
        value
    ).strip()




def extract_price(text):
    if not text:
        return None

    match = re.search(
        r"([$€£])?\s*([\d,.]+)\s*(USD|EUR|LBP|LBP)?",
        text,
        re.IGNORECASE
    )

    if not match:
        return None

    symbol = match.group(1)

    number = match.group(2)

    currency = match.group(3)

    number = re.sub(
        r"[^\d.]",
        "",
        number
    )

    try:
        price_number = float(number)
    except ValueError:
        return None

    if currency:
        currency = currency.upper()

    elif symbol == "$":
        currency = "USD"

    elif symbol == "€":
        currency = "EUR"

    elif symbol == "£":
        currency = "GBP"

    return {
        "price": text,
        "price_number": price_number,
        "currency": currency,
    }



# ITEM ID


def extract_item_id(url):
    if not url:
        return None

    patterns = [
        r"/item/(\d+)",
        r"/listing/(\d+)",
    ]

    for pattern in patterns:

        match = re.search(
            pattern,
            url
        )

        if match:
            return match.group(1)

    return None


def parse_listing_card(card, base_url=""):
    text = clean_text(
        card.get_text(" ", strip=True)
    )

    if not text:
        return None

   
    # TITLE
   
    title = None

    title_element = card.find(
        ["h1", "h2", "h3", "h4"]
    )

    if title_element:
        title = clean_text(
            title_element.get_text(
                " ",
                strip=True
            )
        )

    if not title:
        title = text[:300]

     
    # LINK
     

    url = None

    link_element = card.find(
        "a",
        href=True
    )

    if link_element:
        url = urljoin(
            base_url,
            link_element["href"]
        )

     

    price_data = extract_price(text)

    if price_data:
        price = price_data["price"]
        price_number = price_data[
            "price_number"
        ]
        currency = price_data[
            "currency"
        ]

    else:
        price = None
        price_number = None
        currency = None
 

    image_urls = []

    for image in card.find_all(
        "img"
    ):

        src = (
            image.get("src")
            or image.get("data-src")
        )

        if src:
            image_urls.append(
                urljoin(
                    base_url,
                    src
                )
            )

    return {
        "title": title,
        "body_text": text,
        "price": price,
        "price_number": price_number,
        "currency": currency,
        "url": url,
        "image_urls": image_urls,
        "facebook_item_id": extract_item_id(
            url
        ),
    }


 

def parse_html(
    html,
    base_url=""
):
    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    listings = []

    # Generic card detection.
    cards = soup.select(
        "[data-listing], "
        ".listing-card, "
        ".vehicle-card, "
        "article"
    )

    for card in cards:

        listing = parse_listing_card(
            card,
            base_url=base_url
        )

        if listing:
            listings.append(
                listing
            )

    return listings