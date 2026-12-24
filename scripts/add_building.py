"""Add a building to buildings.yaml from the "Add a building" issue form.

Reads the issue body from the ISSUE_BODY environment variable (set by the
workflow) and appends the building, keeping the file's comments intact.
Prints a one-line result for the workflow to post back on the issue.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "buildings.yaml"
sys.path.insert(0, str(ROOT))


def parse_issue_form(body: str) -> dict[str, str]:
    """GitHub issue forms render as '### Label' followed by the answer."""
    fields, label = {}, None
    for line in body.replace("\r\n", "\n").split("\n"):
        h = re.match(r"^###\s+(.+?)\s*$", line)
        if h:
            label = h.group(1).strip().lower()
            fields[label] = ""
        elif label is not None and line.strip():
            fields[label] = (fields[label] + " " + line.strip()).strip()
    return {k: ("" if v == "_No response_" else v) for k, v in fields.items()}


def yaml_quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def add(body: str, config: Path = CONFIG) -> str:
    from scraper.platforms import PLATFORMS

    f = parse_issue_form(body)
    name = f.get("building name", "").strip()
    url = f.get("website url", "").strip()
    plat = (f.get("platform", "").split() or [""])[0].lower()

    if not name:
        raise ValueError("Building name is empty.")
    if not re.match(r"^https?://\S+$", url):
        raise ValueError(f"That doesn't look like a website URL: {url!r}")
    if plat not in PLATFORMS:
        raise ValueError(f"No scraper module for platform {plat!r} yet. Supported: {', '.join(sorted(PLATFORMS))}")
    if plat == "camden" and "camdenliving.com" not in url:
        raise ValueError("The camden platform only works with camdenliving.com URLs.")
    if plat == "simpson" and "simpsonpropertygroup.com" not in url:
        raise ValueError("The simpson platform only works with simpsonpropertygroup.com URLs.")

    existing = (yaml.safe_load(config.read_text()) or {}).get("buildings", [])
    if any(b["name"].lower() == name.lower() for b in existing):
        raise ValueError(f"'{name}' is already being tracked.")
    if any(b["url"].rstrip("/") == url.rstrip("/") for b in existing):
        raise ValueError("That URL is already being tracked.")

    text = config.read_text().rstrip("\n")
    text += (f"\n\n  - name: {yaml_quote(name)}\n    platform: {plat}\n"
             f"    url: {yaml_quote(url)}\n    active: true\n")
    yaml.safe_load(text)  # make sure the file is still valid before saving
    config.write_text(text)
    return f"Added **{name}** ({plat}). It will be included in the next run -- starting one now."


if __name__ == "__main__":
    try:
        print(add(os.environ["ISSUE_BODY"]))
    except ValueError as e:
        print(f"Couldn't add this building: {e}")
        sys.exit(1)
