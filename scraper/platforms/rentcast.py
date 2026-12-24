"""RentCast API (rentcast.io) -- licensed rental-listing data, for buildings whose
own website can't be read (e.g. Hanover Dilworth, which blocks automated visitors).

Needs a free RentCast API key stored as the GitHub secret RENTCAST_API_KEY.

Cost control: the free plan includes 50 requests/month and RentCast bills $0.20 for
each request over that, with no automatic cutoff. This module counts every request
it makes in the database and refuses to go past MONTHLY_REQUEST_CAP (default 45),
so the tracker can never run up a bill. One building = one request per run.

buildings.yaml entry:
  - name: Hanover Dilworth
    platform: rentcast
    url: https://www.hanoverdilworth.com/...        # used for the dashboard link
    address: 711 E Morehead St, Charlotte, NC 28202 # what RentCast searches for
    match: 711 E Morehead                           # keep only listings whose street line contains this
    # search: {zipCode: "28203"}                    # optional: search an area instead of the address
"""
from __future__ import annotations

import datetime as dt
import os
import re

import requests

from .base import Listing, platform, plausible_rent, dedupe, remember_page
from .. import storage

API = "https://api.rentcast.io/v1/listings/rental/long-term"
MONTHLY_REQUEST_CAP = int(os.environ.get("RENTCAST_MONTHLY_CAP", "45"))


class QuotaReached(RuntimeError):
    pass


def month_key() -> str:
    return dt.date.today().strftime("%Y-%m")


def requests_used(conn) -> int:
    row = conn.execute("SELECT count FROM api_usage WHERE service='rentcast' AND month=?", (month_key(),)).fetchone()
    return row[0] if row else 0


def record_request(conn) -> None:
    conn.execute(
        "INSERT INTO api_usage (service, month, count) VALUES ('rentcast', ?, 1) "
        "ON CONFLICT(service, month) DO UPDATE SET count = count + 1", (month_key(),))
    conn.commit()


def unit_label(line2: str | None) -> str:
    return re.sub(r"^(apt\.?|apartment|unit|ste\.?|suite|#)\s*", "", (line2 or "").strip(), flags=re.I).lstrip("#").strip()


def to_listings(data: list[dict], match: str) -> list[Listing]:
    out = []
    want = match.lower().strip()
    for item in data or []:
        if str(item.get("status", "Active")).lower() != "active":
            continue
        line1 = str(item.get("addressLine1") or item.get("formattedAddress") or "")
        if want and want not in line1.lower():
            continue
        price = item.get("price")
        price = int(price) if isinstance(price, (int, float)) else None
        if not plausible_rent(price):
            continue
        beds = item.get("bedrooms")
        beds = float(beds) if isinstance(beds, (int, float)) else None
        baths = item.get("bathrooms")
        sqft = item.get("squareFootage")
        plan = "Studio" if beds == 0 else (f"{int(beds)} bed" if beds is not None else "Unit")
        dom = item.get("daysOnMarket")
        out.append(Listing(
            plan=plan,
            unit=unit_label(item.get("addressLine2")),
            price=price,
            beds=beds,
            baths=float(baths) if isinstance(baths, (int, float)) else None,
            sqft=int(sqft) if isinstance(sqft, (int, float)) else None,
            available=f"listed {dom} days (via RentCast)" if isinstance(dom, int) else "via RentCast",
        ))
    return dedupe(out)


def scrape_building(building: dict) -> list[Listing]:
    key = os.environ.get("RENTCAST_API_KEY", "").strip()
    if not key:
        raise RuntimeError("RENTCAST_API_KEY secret is not set (repo Settings -> Secrets and variables -> Actions)")
    address = building.get("address") or ""
    search = building.get("search")            # optional override, e.g. {"zipCode": "28203"}
    if not address and not search:
        raise RuntimeError("rentcast buildings need an 'address' (or a 'search') in buildings.yaml")

    conn = storage.connect()
    try:
        used = requests_used(conn)
        if used >= MONTHLY_REQUEST_CAP:
            raise QuotaReached(f"monthly RentCast limit reached ({used}/{MONTHLY_REQUEST_CAP}); skipping until next month")
        params = {**(search or {"address": address}), "status": "Active", "limit": 500}
        resp = requests.get(API, params=params, headers={"X-Api-Key": key, "Accept": "application/json"}, timeout=45)
        if resp.status_code == 200:          # RentCast bills only successful (HTTP 200) requests
            record_request(conn)
        remember_page(f"{API} {params}", resp.status_code, resp.text[:20000])
        if resp.status_code == 404:          # RentCast answers 404 when nothing matches
            return []
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):           # single-listing response shape
            data = [data]
        return to_listings(data, building.get("match", address.split(",")[0]))
    finally:
        conn.close()


@platform("rentcast")
def scrape(url: str) -> list[Listing]:   # registry signature; run.py passes the whole building instead
    raise RuntimeError("rentcast is called with the building entry, not a URL")


scrape.needs_building = True
scrape.building_fn = scrape_building
