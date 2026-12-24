"""Entrata sites (footer: "Powered By: Entrata"), e.g. Hanover Dilworth.

These pages load floor plans with JavaScript, so this module opens the page in a
headless Chrome (Playwright), switches to List view, clicks each bedroom tab
(Studio, 1 Bedroom, ...), and reads rows that look like:

    A
    Studio, 1 Bath
    560 SqFt
    Starting from
    $1,687/month
    Calculate
    12mo lease
    1 Available

Give it the page that shows the floor-plan widget, e.g.
https://www.hanoverdilworth.com/charlotte/hanover-dilworth/conventional/
"""
from __future__ import annotations

import re

from .base import Listing, platform, to_int, to_float, plausible_rent, dedupe, USER_AGENT, remember_page

SPEC = re.compile(r"^(?P<beds>Studio|\d(?:\.\d)?\s*Bed(?:room)?s?)\s*,\s*(?P<baths>\d(?:\.\d)?)\s*Baths?$", re.I)
SQFT = re.compile(r"^(?P<sqft>\d[\d,]*)(?:\s*-\s*\d[\d,]*)?\s*Sq\.?\s*Ft\.?$", re.I)
PRICE = re.compile(r"\$(?P<price>[\d,]+)(?:\.\d\d)?\s*(?:-\s*\$[\d,]+(?:\.\d\d)?\s*)?/\s*mo(?:nth)?", re.I)
LEASE = re.compile(r"^(\d{1,2})\s*mo\.?\s*lease", re.I)
AVAIL = re.compile(r"^(\d+)\s+Available", re.I)
TABS = ["Studio", "1 Bedroom", "2 Bedroom", "3 Bedroom", "4 Bedroom"]
NOISE = {"calculate", "starting from", "", "plan", "list", "fav"}


def parse_text(text: str) -> list[Listing]:
    """Parse the page's visible text (one cell per line, as the browser renders it)."""
    lines = [l.strip() for l in text.splitlines()]
    lines = [l for l in lines if l]
    out = []
    for i, line in enumerate(lines):
        spec = SPEC.match(line)
        if not spec or i == 0:
            continue
        plan = lines[i - 1]
        if plan.lower() in NOISE or len(plan) > 40 or SPEC.match(plan):
            continue
        sqft = price = None
        notes = []
        # read forward until the next row's spec line
        for nxt in lines[i + 1:i + 12]:
            if SPEC.match(nxt):
                break
            if sqft is None and (m := SQFT.match(nxt)):
                sqft = to_int(m["sqft"])
            elif price is None and (m := PRICE.search(nxt)):
                price = to_int(m["price"])
            elif m := LEASE.match(nxt):
                notes.append(f"{m.group(1)}-mo lease")
            elif m := AVAIL.match(nxt):
                notes.insert(0, f"{m.group(1)} available")
        if not plausible_rent(price):
            continue                      # e.g. "Call for pricing"
        out.append(Listing(
            plan=plan,
            price=price,
            beds=to_float(spec["beds"]),
            baths=to_float(spec["baths"]),
            sqft=sqft,
            available=" · ".join(notes),
        ))
    # the same plan can appear on more than one tab; keep its lowest price
    best: dict[str, Listing] = {}
    for l in out:
        if l.plan not in best or l.price < best[l.plan].price:
            best[l.plan] = l
    return dedupe(list(best.values()))


def render_all_tabs(url: str, timeout_ms: int = 30000) -> str:
    """Open the page in headless Chrome and return the text of every bedroom tab."""
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    chunks = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=USER_AGENT, viewport={"width": 1400, "height": 1000})
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            page.get_by_text(re.compile(r"\d[\d,]*\s*SqFt", re.I)).first.wait_for(timeout=timeout_ms)
        except PWTimeout:
            pass
        # switch to List view if the toggle exists
        try:
            page.get_by_text("List", exact=True).first.click(timeout=3000)
            page.wait_for_timeout(1500)
        except Exception:
            pass
        chunks.append(page.inner_text("body"))
        for tab in TABS:
            loc = page.get_by_text(tab, exact=True)
            if loc.count() == 0:
                continue
            try:
                loc.first.click(timeout=3000)
                page.wait_for_timeout(1500)
                chunks.append(page.inner_text("body"))
            except Exception:
                continue
        browser.close()
    text = "\n".join(chunks)
    remember_page(url, "rendered", text)
    return text


@platform("entrata")
def scrape(url: str) -> list[Listing]:
    return parse_text(render_all_tabs(url))
