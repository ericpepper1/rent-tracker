"""Simpson Property Group sites (simpsonpropertygroup.com), e.g. Silos South End.

Their floor-plan page lists individual apartments (data from RentCafe/Yardi):
    Apt #1208 - Avalon
    Studio / 1 Bathroom
    596 Sq Ft
    Total Monthly Leasing Price $1,587 - $2,022
    Base Rent $1,455 - $1,890
    Available Now

Price recorded: the lowest base rent (fee-inclusive total kept in the notes).
Each apartment is tracked separately, so you can follow a specific unit.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import Listing, platform, fetch, to_int, to_float, plausible_rent, dedupe

MONEY = r"\$\s*[\d,]+(?:\.\d\d)?"
UNIT = re.compile(
    r"Apt\.?\s*#\s*(?P<unit>[\w\-]+)\s*-\s*(?P<plan>\S.{0,40}?)\s*"
    r"(?P<beds>Studio|\d(?:\.\d)?\s*Bed(?:room)?s?)\s*/\s*"
    r"(?P<baths>\d(?:\.\d)?)\s*Bath(?:room)?s?\s*"
    r"(?:(?P<sqft>\d[\d,]*)\s*Sq\.?\s*Ft\.?)?"
    r"(?P<body>(?:(?!Apt\.?\s*#).){0,300})",          # everything up to the next apartment
    re.I | re.S,
)
TOTAL = re.compile(r"Total Monthly Leasing Price\s*(" + MONEY + r"(?:\s*-\s*" + MONEY + r")?)", re.I)
BASE = re.compile(r"Base Rent\s*(" + MONEY + r")(?:\s*-\s*" + MONEY + r")?", re.I)
STARTING = re.compile(r"(?:Starting at|From)\s*(" + MONEY + ")", re.I)
AVAIL = re.compile(r"Available\s+(Now|Today|\d{1,2}/\d{1,2}/\d{2,4})", re.I)


def parse(html: str) -> list[Listing]:
    text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" "))
    out = []
    for m in UNIT.finditer(text):
        body = m["body"] or ""
        base, total, start = BASE.search(body), TOTAL.search(body), STARTING.search(body)
        if base:
            price = to_int(base.group(1))
        elif total:
            price = to_int(total.group(1).split("-")[0])
        elif start:
            price = to_int(start.group(1))
        else:
            continue
        if not plausible_rent(price):
            continue
        avail = AVAIL.search(body)
        when = avail.group(1) if avail else ""
        if total and base:   # base rent is the price, so show the fee-inclusive total as a note
            fees = f"total w/ fees {total.group(1).replace(' ', '')}/mo"
            note = f"Avail. {when} · {fees}" if when else fees
        else:                # plain move-in date; the dashboard shows it as "Avail. <date>"
            note = when
        out.append(Listing(
            plan=m["plan"].strip(" -"),
            unit=m["unit"],
            price=price,
            beds=to_float(m["beds"]),
            baths=to_float(m["baths"]),
            sqft=to_int(m["sqft"]),
            available=note,
        ))
    return dedupe(out)


@platform("simpson")
def scrape(url: str) -> list[Listing]:
    return parse(fetch(url))
