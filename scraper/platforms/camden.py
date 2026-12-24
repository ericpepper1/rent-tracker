"""Camden Property Trust sites (camdenliving.com).

Works for any Camden community: give it the community URL, e.g.
https://www.camdenliving.com/apartments/charlotte-nc/camden-grandview

NOTE FOR ERIC: your existing desktop script already works against Camden.
When you have it back, paste its parsing logic into `parse()` below (or send
it to Claude) -- it just needs to return a list of Listing objects.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import Listing, platform, fetch, to_int, to_float, plausible_rent, embedded_json_blobs, walk_for_listings, dedupe

# Camden's "available apartments" page lists each floor plan like:
#   B6  Bed 2 Beds  Bath 2 Baths  Floorplan 1,319 SqFt  Only 2 Available!  4/4/2025  Starting Price  $2,369
CARD = re.compile(
    r"\b(?P<plan>[A-Z]{1,3}\d[\w.\-]*)\s+"
    r"Bed\s*(?P<beds>Studio|\d+(?:\.\d)?)\s*(?:Beds?)?\s*"
    r"Bath\s*(?P<baths>\d+(?:\.\d)?)\s*Baths?\s*"
    r"Floorplan\s*(?P<sqft>[\d,]+)\s*SqFt"
    r"(?P<middle>.{0,120}?)"
    r"Starting Price\s*\$(?P<price>[\d,]+)",
    re.S | re.I,
)
AVAIL = re.compile(r"(Tomorrow|Today|Now|\d{1,2}/\d{1,2}/\d{2,4})", re.I)


def listings_url(url: str) -> str:
    url = url.split("?")[0].rstrip("/")
    return url if url.endswith("available-apartments") else url + "/available-apartments"


def parse(html: str) -> list[Listing]:
    # 1) Structured data embedded in the page, if Camden exposes it
    for blob in embedded_json_blobs(html):
        found = walk_for_listings(blob)
        if len(found) >= 2:
            return found

    # 2) Fall back to reading the visible floor-plan cards
    text = BeautifulSoup(html, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", text)
    out = []
    for m in CARD.finditer(text):
        price = to_int(m["price"])
        if not plausible_rent(price):
            continue
        avail = AVAIL.search(m["middle"] or "")
        out.append(Listing(
            plan=m["plan"],
            price=price,
            beds=to_float(m["beds"]),
            baths=to_float(m["baths"]),
            sqft=to_int(m["sqft"]),
            available=avail.group(1) if avail else "",
        ))
    return dedupe(out)


@platform("camden")
def scrape(url: str) -> list[Listing]:
    return parse(fetch(listings_url(url)))
