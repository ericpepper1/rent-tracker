"""Turn the SQLite history into docs/data.json for the phone dashboard.

data.json contains:
  buildings[]  -- each building's floor plans/units with full price history
  trends       -- per building, per bedroom count: lowest listed rent each day
  changes[]    -- every price change, new listing and removal, newest first
"""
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
HISTORY_DAYS = 400


def bed_bucket(beds) -> str | None:
    if beds is None:
        return None
    return "3" if beds >= 3 else str(int(beds))


def build() -> dict:
    conn = storage.connect()
    cfg = yaml.safe_load((ROOT / "buildings.yaml").read_text()) or {}
    configured = {b["name"]: b for b in cfg.get("buildings", [])}

    rows = conn.execute("SELECT * FROM observations ORDER BY scraped_on").fetchall()
    runs = {r["building"]: dict(r) for r in conn.execute(
        "SELECT * FROM runs r WHERE scraped_on = (SELECT MAX(scraped_on) FROM runs WHERE building=r.building)")}
    # days each building was successfully scraped (so a failed day isn't read as "everything left")
    ok_days: dict[str, list[str]] = defaultdict(list)
    for r in conn.execute("SELECT scraped_on, building FROM runs WHERE status='ok' ORDER BY scraped_on"):
        ok_days[r["building"]].append(r["scraped_on"])

    history: dict = defaultdict(lambda: defaultdict(list))      # [building][(plan, unit)] -> [[day, price]]
    trend_raw: dict = defaultdict(lambda: defaultdict(dict))    # [building][beds][day] -> min price
    latest_day: dict[str, str] = {}
    info: dict = {}
    for r in rows:
        b, key = r["building"], (r["plan"], r["unit"])
        history[b][key].append([r["scraped_on"], r["price"]])
        latest_day[b] = max(latest_day.get(b, ""), r["scraped_on"])
        info[(b,) + key] = r
        bucket = bed_bucket(r["beds"])
        if bucket is not None:
            day = trend_raw[b][bucket]
            day[r["scraped_on"]] = min(day.get(r["scraped_on"], 10 ** 9), r["price"])

    changes = []
    buildings = []
    for name in sorted(set(configured) | set(history)):
        plans = []
        days = ok_days.get(name, [])
        first_ok = days[0] if days else None
        for (plan, unit), series in history.get(name, {}).items():
            r = info[(name, plan, unit)]
            current = series[-1][0] == latest_day.get(name)
            label = plan + (f" #{unit}" if unit else "")
            base = {"building": name, "plan": label, "beds": r["beds"]}
            # change events
            if first_ok and series[0][0] > first_ok:
                changes.append({**base, "day": series[0][0], "type": "new", "price": series[0][1]})
            for (d0, p0), (d1, p1) in zip(series, series[1:]):
                if p1 != p0:
                    changes.append({**base, "day": d1, "type": "price", "old": p0, "price": p1})
            if not current and days:
                gone = next((d for d in days if d > series[-1][0]), None)
                if gone:
                    changes.append({**base, "day": gone, "type": "gone", "price": series[-1][1]})
            plans.append({
                "plan": plan, "unit": unit, "beds": r["beds"], "baths": r["baths"], "sqft": r["sqft"],
                "price": series[-1][1], "available": r["available"] or "", "listed": current,
                "first_price": series[0][1], "first_seen": series[0][0], "last_seen": series[-1][0],
                "low": min(p for _, p in series), "high": max(p for _, p in series),
                "history": series[-HISTORY_DAYS:],
            })
        plans.sort(key=lambda p: (not p["listed"], p["beds"] if p["beds"] is not None else 99, p["price"]))
        c = configured.get(name, {})
        buildings.append({
            "name": name, "url": c.get("url", ""), "platform": c.get("platform", ""),
            "active": c.get("active", True), "last_scraped": latest_day.get(name, ""),
            "last_run": runs.get(name), "plans": plans,
        })

    trends = {
        b: {beds: sorted([d, p] for d, p in per_day.items())[-HISTORY_DAYS:] for beds, per_day in by_beds.items()}
        for b, by_beds in trend_raw.items()
    }
    changes.sort(key=lambda c: (c["day"], c["building"]), reverse=True)

    return {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "repo": os.environ.get("GITHUB_REPOSITORY", ""),
        "buildings": buildings,
        "trends": trends,
        "changes": changes[:500],
    }


def main() -> None:
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(build(), separators=(",", ":")))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
