"""Copy this file to add a new platform (e.g. rentcafe.py, entrata.py).

1. Rename the file and the @platform name.
2. Make scrape(url) return a list of Listing objects.
3. Add the name to the dropdown in .github/ISSUE_TEMPLATE/add-building.yml.
That's it -- every building on that platform now works.
"""
from __future__ import annotations

from .base import Listing, fetch  # noqa: F401  (add `platform` to the import when you enable it)


# @platform("myplatform")   # <- uncomment and rename
def scrape(url: str) -> list[Listing]:
    html = fetch(url)
    raise NotImplementedError("parse `html` into Listing(plan=..., price=..., beds=..., ...) objects")
