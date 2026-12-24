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

import yaml

from . import storage
from .platforms import PLATFORMS

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "buildings.yaml"
PROBLEMS_FILE = ROOT / "data" / "problems.md"   # read by the workflow to open an alert issue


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
        try:
            listings = scrape(url)
            status = "ok" if listings else "empty"
            storage.save_listings(conn, day, name, listings)
            storage.save_run(conn, day, name, status, len(listings))
            print(f"[{status}] {name}: {len(listings)} listings")
            if not listings:
                problems.append(f"- **{name}** ({plat}): found 0 listings -- the site may have changed "
                                f"its layout, or nothing is listed right now. {url}")
        except Exception as e:  # keep going so one broken site doesn't stop the rest
            storage.save_run(conn, day, name, "error", 0, str(e)[:300])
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
