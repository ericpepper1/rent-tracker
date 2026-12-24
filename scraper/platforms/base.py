"""Shared pieces every platform module uses."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, asdict
from typing import Callable, Iterable

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
REQUEST_DELAY_SECONDS = 4  # be polite: one page every few seconds


@dataclass
class Listing:
    """One price observation. `unit` is empty when a site only shows floor-plan starting prices."""
    plan: str
    price: int
    beds: float | None = None   # 0 = studio
    baths: float | None = None
    sqft: int | None = None
    unit: str = ""
    available: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---- platform registry -----------------------------------------------------
PLATFORMS: dict[str, Callable[[str], list[Listing]]] = {}


def platform(name: str):
    """Decorator: @platform("camden") registers a scrape(url) function."""
    def wrap(fn):
        PLATFORMS[name] = fn
        return fn
    return wrap


# ---- helpers -----------------------------------------------------------------
_last_request = 0.0
LAST_PAGE = {"url": "", "status": None, "text": ""}   # what the last fetch got (saved when a scrape finds nothing)


def remember_page(url: str, status, content: str) -> None:
    LAST_PAGE.update(url=url, status=status, text=content)


RETRY_WAITS = (15, 45)   # seconds to wait before the 2nd and 3rd attempt


def fetch(url: str, timeout: int = 45, min_gap: float | None = None) -> str:
    """GET a page politely, retrying twice on timeouts / connection drops / server errors.

    min_gap: seconds to leave since the previous request (default REQUEST_DELAY_SECONDS).
    """
    global _last_request
    remember_page(url, None, "")
    gap = REQUEST_DELAY_SECONDS if min_gap is None else min_gap
    for attempt in range(len(RETRY_WAITS) + 1):
        wait = gap - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US"}, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as e:
            _last_request = time.time()
            remember_page(url, f"no response ({type(e).__name__}), attempt {attempt + 1}", "")
            if attempt < len(RETRY_WAITS):
                time.sleep(RETRY_WAITS[attempt])
                continue
            raise
        _last_request = time.time()
        remember_page(url, resp.status_code, resp.text)
        if resp.status_code >= 500 and attempt < len(RETRY_WAITS):
            time.sleep(RETRY_WAITS[attempt])
            continue
        resp.raise_for_status()
        return resp.text


def to_int(text) -> int | None:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return int(text)
    m = re.search(r"\d[\d,]*", str(text))
    return int(m.group().replace(",", "")) if m else None


def to_float(text) -> float | None:
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    if "studio" in str(text).lower():
        return 0.0
    m = re.search(r"\d+(\.\d+)?", str(text))
    return float(m.group()) if m else None


def plausible_rent(price: int | None) -> bool:
    return price is not None and 300 <= price <= 25000


# ---- extractors platform modules can reuse ---------------------------------------
PRICE_KEYS = ("rent", "price", "minrent", "startingprice", "baserent", "marketrent", "amount")
NAME_KEYS = ("floorplanname", "floorplan", "planname", "name", "unitnumber", "unit", "title")


def embedded_json_blobs(html: str) -> Iterable[object]:
    """Yield JSON objects embedded in the page (Next.js data, JSON-LD, state blobs)."""
    patterns = [
        r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
        r'<script[^>]+type="application/json"[^>]*>(.*?)</script>',
    ]
    for pat in patterns:
        for raw in re.findall(pat, html, flags=re.S | re.I):
            try:
                yield json.loads(raw)
            except (ValueError, TypeError):
                continue


def walk_for_listings(obj: object) -> list[Listing]:
    """Find dicts that look like a floor plan or unit (a name-ish key + a rent-ish key)."""
    found: list[Listing] = []

    def visit(node):
        if isinstance(node, dict):
            low = {k.lower(): v for k, v in node.items() if isinstance(k, str)}
            price = next((to_int(low[k]) for k in PRICE_KEYS if k in low and not isinstance(low[k], (dict, list))), None)
            name = next((str(low[k]) for k in NAME_KEYS if k in low and isinstance(low[k], (str, int))), None)
            if name and plausible_rent(price):
                found.append(Listing(
                    plan=name.strip(),
                    price=price,
                    beds=to_float(low.get("beds", low.get("bedrooms"))),
                    baths=to_float(low.get("baths", low.get("bathrooms"))),
                    sqft=to_int(low.get("sqft", low.get("squarefeet", low.get("squarefootage")))),
                    unit=str(low.get("unitnumber", "") or ""),
                ))
            for v in node.values():
                visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(obj)
    return dedupe(found)


def dedupe(listings: list[Listing]) -> list[Listing]:
    seen, out = set(), []
    for l in listings:
        key = (l.plan, l.unit, l.price)
        if key not in seen:
            seen.add(key)
            out.append(l)
    return out
