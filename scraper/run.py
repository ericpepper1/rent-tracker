"""Daily run: scrape every building in buildings.yaml and store the results.

    python -m scraper.run            # all buildings
    python -m scraper.run "Camden"   # only buildings whose name contains "Camden"
"""
from __future__ import annotations

import datetime as dt
import sys
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import yaml

import re

from bs4 import BeautifulSoup

from . import storage
from .platforms import PLATFORMS
from .platforms.base import LAST_PAGE

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "buildings.yaml"
PROBLEMS_FILE = ROOT / "data" / "problems.md"   # read by the workflow to open an alert issue
DEBUG_DIR = ROOT / "data" / "debug"              # page text saved when a building finds nothing


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def save_debug(name: str) -> None:
    """Save the visible text of the page we got, so a human (or Claude) can see why parsing failed."""
    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    raw = LAST_PAGE.get("text") or ""
    text = raw if LAST_PAGE.get("status") == "rendered" else BeautifulSoup(raw, "html.parser").get_text("\n")
    text = re.sub(r"\n\s*\n+", "\n", text)[:60000]
    header = f"url: {LAST_PAGE.get('url')}\nstatus: {LAST_PAGE.get('status')}\nsaved: {dt.datetime.now().isoformat(timespec='minutes')}\n\n"
    (DEBUG_DIR / f"{slug(name)}.txt").write_text(header + text)


def clear_debug(name: str) -> None:
    (DEBUG_DIR / f"{slug(name)}.txt").unlink(missing_ok=True)


def load_buildings() -> list[dict]:
    data = yaml.safe_load(CONFIG.read_text()) or {}
    return [b for b in data.get("buildings", []) if b.get("active", True)]


def main(argv: list[str]) -> int:
    only = argv[0].lower() if argv else None
    day = dt.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    conn = storage.connect()
    problems = []

    for b in load_buildings():
        name, plat, url = b["name"], b.get("platform", ""), b["url"]
        if only and only not in name.lower():
            continue
        scrape = PLATFORMS.get(plat)
        if scrape is None:
            msg = f"no scraper module for platform '{plat}'"
            storage.save_run(conn, day, name, "error", 0, msg)
            problems.append(f"- **{name}**: {msg}")
            continue
        LAST_PAGE.update(url="", status=None, text="")
        try:
            listings = scrape.building_fn(b) if getattr(scrape, "needs_building", False) else scrape(url)
            status = "ok" if listings else "empty"
            storage.save_listings(conn, day, name, listings)
            storage.save_run(conn, day, name, status, len(listings))
            print(f"[{status}] {name}: {len(listings)} listings")
            if listings:
                clear_debug(name)
            else:
                save_debug(name)
                problems.append(f"- **{name}** ({plat}): found 0 listings -- the site may have changed "
                                f"its layout, or nothing is listed right now. Page text saved to "
                                f"`data/debug/{slug(name)}.txt`. {url}")
        except Exception as e:  # keep going so one broken site doesn't stop the rest
            storage.save_run(conn, day, name, "error", 0, str(e)[:300])
            save_debug(name)
            if isinstance(e, (requests.ConnectionError, requests.Timeout)):
                problems.append(f"- **{name}** ({plat}): the site didn't respond after 3 tries "
                                f"(`{type(e).__name__}`). Often temporary; if it repeats daily, the site "
                                f"may be blocking GitHub's servers.")
            else:
                problems.append(f"- **{name}** ({plat}): `{type(e).__name__}: {str(e)[:200]}`")
            print(f"[error] {name}: {e}")
            traceback.print_exc()
        conn.commit()

    conn.close()
    PROBLEMS_FILE.parent.mkdir(exist_ok=True)
    PROBLEMS_FILE.write_text("\n".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
