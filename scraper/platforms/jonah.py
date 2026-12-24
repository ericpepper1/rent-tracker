"""Sites built by Jonah Digital (jonahdigital.com). Footer says "Jonah Digital Agency".

Handles two versions of their floor-plan template:

Older (e.g. Bond on Mint, Centro NoDa -- Centro leaves out sq ft):
    View Floorplan S1 Studio1 bath569 - 591 sq. ft. Starting at $1,731 Only 1 Left!
    View Floorplan S1B+ Studio1 bath Starting at $1,224 Virtual Tour

Newer, Greystar-managed (e.g. Enclave / Overlook at Radius Dilworth):
    View Floorplan Podium - SA Studio1 bath506 sq. ft. $1,661.56 - $1,823.56 /mo* Only 3 left!
    16 months $1,499 - $1,661 Base Rent * Total Monthly Leasing Price

Price recorded: the lowest BASE RENT when shown (what you'd negotiate, comparable
to other buildings), otherwise the "Starting at" price. The fee-inclusive total
is kept in the notes. Plans showing "Contact Us" are skipped.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from .base import Listing, platform, fetch, to_int, to_float, plausible_rent, dedupe

NOT_NEXT = r"(?:(?!View Floorplan|Floorplan)[^$])"   # any char except '$', never crossing into the next card
MONEY = r"\$\s*[\d,]+(?:\.\d\d)?"

CARD = re.compile(
    r"View Floorplan\s+(?P<plan>\S.{0,40}?)\s*"
    r"(?P<beds>Studio|\d(?:\.\d)?\s*bed(?:rooms?|s(?![a-z]))?)\s*"
    r"(?P<baths>\d(?:\.\d)?)\s*bath(?:rooms?|s(?![a-z]))?\s*"
    # optional label such as "Study" or "Private Garage": 1-3 words, never a price phrase
    r"(?:(?P<extra>(?:(?!Contact\b|Starting\b|View\b|Only\b|Virtual\b)[A-Za-z][A-Za-z&/()]*\s*){1,3}?)"
    r"(?=\s*(?:\d[\d,]*(?:\s*-\s*\d[\d,]*)?\s*sq|Starting at|Contact Us|\$)))?\s*"
    r"(?:(?P<sqft>\d[\d,]*)(?:\s*-\s*\d[\d,]*)?\s*sq\.?\s*ft\.?)?"         # some sites (Centro NoDa) omit sq ft
    r"(?P<pre>" + NOT_NEXT + r"{0,40}?)"
    r"(?:"
    r"(?P<contact>Contact Us)"
    r"|Starting at\s*(?P<start>" + MONEY + r")"
    r"|(?P<total>" + MONEY + r"(?:\s*-\s*" + MONEY + r")?)\s*/\s*mo\*?"
    r"(?P<mid>" + NOT_NEXT + r"{0,60})"
    r"(?:(?P<base>" + MONEY + r"(?:\s*-\s*" + MONEY + r")?)\s*Base Rent)?"
    r")"
    r"(?P<after>" + NOT_NEXT + r"{0,40})",
    re.I | re.S,
)
LEFT = re.compile(r"Only\s+\d+\s+left!?", re.I)
TERM = re.compile(r"(\d{1,2})\s*months?", re.I)


def floorplans_url(url: str) -> str:
    url = url.split("?")[0].rstrip("/")
    return url + "/" if url.endswith("/floorplans") else url + "/floorplans/"


def parse(html: str) -> list[Listing]:
    text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" "))
    out = []
    for m in CARD.finditer(text):
        if m["contact"]:
            continue
        if m["base"]:
            price = to_int(m["base"].split("-")[0])
        elif m["start"]:
            price = to_int(m["start"])
        else:
            price = to_int(m["total"].split("-")[0])
        if not plausible_rent(price):
            continue

        around = " ".join(filter(None, [m["pre"], m["mid"], m["after"]]))
        notes = []
        if left := LEFT.search(around):
            notes.append(left.group(0))
        if m["total"]:
            notes.append(f"total w/ fees {m['total'].replace(' ', '')}/mo")
        if term := TERM.search(m["mid"] or ""):
            notes.append(f"{term.group(1)}-mo term")

        plan = re.sub(r"\s+", " ", m["plan"]).strip(" -")
        extra = (m["extra"] or "").strip()
        if extra:
            plan += f" ({extra})"
        out.append(Listing(
            plan=plan,
            price=price,
            beds=to_float(m["beds"]),
            baths=to_float(m["baths"]),
            sqft=to_int(m["sqft"]),
            available=" · ".join(notes),
        ))
    return dedupe(out)


# All Jonah Digital sites share one host, which rate-limits bursts of visits
# (12/24: repeated runs got connection timeouts). Space them out.
JONAH_GAP_SECONDS = 25


@platform("jonah")
def scrape(url: str) -> list[Listing]:
    return parse(fetch(floorplans_url(url), min_gap=JONAH_GAP_SECONDS))
