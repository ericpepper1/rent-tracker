"""Camden Property Trust sites (camdenliving.com).

Works for any Camden community: give it the community URL, e.g.
https://www.camdenliving.com/apartments/charlotte-nc/camden-grandview

Reads floor-plan "starting price" cards. Anything under the page's
"Similar homes at nearby Camden communities" section is ignored.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import Listing, platform, fetch, to_int, to_float, plausible_rent, dedupe

# Camden's "available apartments" page lists each floor plan like (live page, Dec 2026):
#   B6  2 Beds  2 Baths  1,319 SqFt  Only 2 Available!  12/26/2026  Starting Price  $2,309
# Older markup also had icon labels:  B6 Bed 2 Beds Bath 2 Baths Floorplan 1,319 SqFt ...
NOT_CARD = r"(?:(?!SqFt|Starting Price).)"
CARD = re.compile(
    r"\b(?P<plan>[A-Z]{1,3}\d[\w.\-]*?)\s*"
    r"(?:Bed\s*)?(?P<beds>Studio|\d(?:\.\d)?)\s*(?:Beds?|Bedrooms?)?\s*"
    r"(?:Bath\s*)?(?P<baths>\d+(?:\.\d)?)\s*(?:Baths?|Bathrooms?)\s*"
    r"(?:Floorplan\s*)?(?P<sqft>[\d,]+)\s*Sq\.?\s*Ft"
    r"(?P<middle>" + NOT_CARD + r"{0,120}?)"
    r"(?:Starting Price\s*)?\$\s*(?P<price>[\d,]+)",
    re.S | re.I,
)
AVAIL = re.compile(r"(Tomorrow|Today|Now|\d{1,2}/\d{1,2}/\d{2,4})", re.I)
# Everything after this heading is OTHER Camden communities -- never parse it
CUTOFF = re.compile(r"Similar homes at nearby Camden communities", re.I)


def listings_url(url: str) -> str:
    url = url.split("?")[0].rstrip("/")
    return url if url.endswith("available-apartments") else url + "/available-apartments"


def parse(html: str) -> list[Listing]:
    text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" "))
    if cut := CUTOFF.search(text):
        text = text[:cut.start()]
    out = []
    for m in CARD.finditer(text):
        price = to_int(m["price"])
        if not plausible_rent(price):
            continue
        middle = m["middle"] or ""
        avail = AVAIL.search(middle)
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
