"""Turn the SQLite history into docs/data.json for the phone dashboard."""
from __future__ import annotations

import datetime as dt
import json
import os
from collections import defaultdict
from pathlib import Path

import yaml

from . import storage

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data.json"


def build() -> dict:
    conn = storage.connect()
    cfg = yaml.safe_load((ROOT / "buildings.yaml").read_text()) or {}
    configured = {b["name"]: b for b in cfg.get("buildings", [])}

    rows = conn.execute("SELECT * FROM observations ORDER BY scraped_on").fetchall()
    runs = {r["building"]: dict(r) for r in conn.execute(
        "SELECT * FROM runs r WHERE scraped_on = (SELECT MAX(scraped_on) FROM runs WHERE building=r.building)")}

    # history[building][(plan, unit)] = [(day, price), ...]
    history: dict = defaultdict(lambda: defaultdict(list))
    latest_day: dict[str, str] = {}
    info: dict = {}
    for r in rows:
        key = (r["plan"], r["unit"])
        history[r["building"]][key].append([r["scraped_on"], r["price"]])
        latest_day[r["building"]] = r["scraped_on"]
        info[(r["building"],) + key] = r

    buildings = []
    for name in sorted(set(configured) | set(history)):
        plans = []
        for (plan, unit), series in history.get(name, {}).items():
            r = info[(name, plan, unit)]
            current = series[-1][0] == latest_day.get(name)
            first = series[0][1]
            plans.append({
                "plan": plan, "unit": unit, "beds": r["beds"], "baths": r["baths"], "sqft": r["sqft"],
                "price": series[-1][1], "available": r["available"] or "", "listed": current,
                "first_price": first, "low": min(p for _, p in series), "high": max(p for _, p in series),
                "history": series[-120:],          # ~4 months for sparklines
            })
        plans.sort(key=lambda p: (not p["listed"], p["beds"] if p["beds"] is not None else 99, p["price"]))
        c = configured.get(name, {})
        buildings.append({
            "name": name, "url": c.get("url", ""), "platform": c.get("platform", ""),
            "active": c.get("active", True), "last_scraped": latest_day.get(name, ""),
            "last_run": runs.get(name), "plans": plans,
        })

    return {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "repo": os.environ.get("GITHUB_REPOSITORY", ""),
        "buildings": buildings,
    }


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(), separators=(",", ":")))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
