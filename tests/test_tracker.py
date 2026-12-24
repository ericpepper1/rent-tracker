import json
from pathlib import Path

import pytest

from scraper.platforms import camden, PLATFORMS, Listing
from scraper.platforms.base import walk_for_listings

FIX = Path(__file__).parent / "fixtures"


def test_camden_parses_floor_plan_cards():
    found = camden.parse((FIX / "camden_sample.html").read_text())
    by_plan = {l.plan: l for l in found}
    assert set(by_plan) == {"A2", "B6", "B9"}
    b6 = by_plan["B6"]
    assert (b6.price, b6.beds, b6.baths, b6.sqft, b6.available) == (2369, 2.0, 2.0, 1319, "4/4/2025")
    assert by_plan["A2"].available == "Tomorrow"


def test_camden_url_normalization():
    base = "https://www.camdenliving.com/apartments/charlotte-nc/camden-grandview"
    assert camden.listings_url(base) == base + "/available-apartments"
    assert camden.listings_url(base + "/available-apartments?x=1") == base + "/available-apartments"


def test_json_walker_finds_units():
    blob = {"props": {"units": [{"unitNumber": "815", "rent": "$2,399", "beds": 2, "baths": 2, "sqft": 1319},
                                {"unitNumber": "817", "rent": 2329, "beds": 2}, {"name": "pool", "price": 5}]}}
    found = walk_for_listings(blob)
    assert {(l.plan, l.price) for l in found} == {("815", 2399), ("817", 2329)}


ISSUE = """### Building name

Camden South End

### Website URL

https://www.camdenliving.com/apartments/charlotte-nc/camden-south-end

### Platform

camden
"""


def test_add_building_from_issue(tmp_path):
    from scripts.add_building import add
    cfg = tmp_path / "buildings.yaml"
    cfg.write_text((Path(__file__).parent.parent / "buildings.yaml").read_text())
    msg = add(ISSUE, cfg)
    assert "Camden South End" in msg
    import yaml
    names = [b["name"] for b in yaml.safe_load(cfg.read_text())["buildings"]]
    assert names[-1] == "Camden South End" and len(names) == 10
    assert "# Buildings to track" in cfg.read_text()  # comments kept
    with pytest.raises(ValueError, match="already"):
        add(ISSUE, cfg)
    with pytest.raises(ValueError, match="URL"):
        add(ISSUE.replace("https://www.camdenliving.com/apartments/charlotte-nc/camden-south-end", "not a url")
                 .replace("Camden South End", "Other"), cfg)


def test_add_building_rejects_uncoded_platforms(tmp_path):
    from scripts.add_building import add
    cfg = tmp_path / "buildings.yaml"
    cfg.write_text((Path(__file__).parent.parent / "buildings.yaml").read_text())
    with pytest.raises(ValueError, match="No scraper module"):
        add(ISSUE.replace("camden\n", "rentcafe\n").replace("Camden South End", "Other"), cfg)
    with pytest.raises(ValueError, match="camdenliving.com"):
        add(ISSUE.replace("www.camdenliving.com", "www.example.com").replace("Camden South End", "Other"), cfg)
    assert "auto" not in PLATFORMS


def test_run_and_export(tmp_path, monkeypatch):
    from scraper import storage, run, export
    db = tmp_path / "prices.db"
    monkeypatch.setattr(storage, "DB_PATH", db)
    monkeypatch.setattr(storage.connect, "__defaults__", (db,))
    monkeypatch.setattr(run, "PROBLEMS_FILE", tmp_path / "problems.md")
    monkeypatch.setattr(run, "DEBUG_DIR", tmp_path / "debug")
    html = (FIX / "camden_sample.html").read_text()
    monkeypatch.setitem(PLATFORMS, "camden", lambda url: camden.parse(html))
    monkeypatch.setitem(PLATFORMS, "jonah", lambda url: [Listing(plan="S1", price=1731, beds=0)])
    monkeypatch.setitem(PLATFORMS, "entrata", lambda url: [Listing(plan="A", price=1687, beds=0)])
    monkeypatch.setitem(PLATFORMS, "simpson", lambda url: [Listing(plan="Avalon", unit="1208", price=1455, beds=0)])
    monkeypatch.setitem(PLATFORMS, "rentcast", lambda url: [Listing(plan="1 bed", unit="913", price=2464, beds=1)])

    assert run.main([]) == 0
    conn = storage.connect(db)
    # simulate an older day with a higher price for B6
    conn.execute("INSERT INTO observations VALUES ('2026-11-01','Camden Grandview','B6','',2469,2,2,1319,'')")
    conn.commit()

    # simulate an older day with a successful run
    conn.execute("INSERT INTO runs VALUES ('2026-11-01','Camden Grandview','ok',1,'')")
    conn.commit()
    data = export.build()
    assert data["trends"]["Camden Grandview"]["2"][0] == ["2026-11-01", 2469]
    b6_change = next(c for c in data["changes"] if c["plan"] == "B6")
    assert (b6_change["type"], b6_change["old"], b6_change["price"]) == ("price", 2469, 2369)
    assert any(c["type"] == "new" and c["plan"] == "A2" for c in data["changes"])
    b = next(x for x in data["buildings"] if x["name"] == "Camden Grandview")
    b6 = next(p for p in b["plans"] if p["plan"] == "B6")
    assert b6["price"] == 2369 and b6["first_price"] == 2469 and b6["listed"]
    assert b["last_run"]["status"] == "ok"
    assert (tmp_path / "problems.md").read_text() == ""
    json.dumps(data)


def test_empty_result_is_flagged(tmp_path, monkeypatch):
    from scraper import storage, run
    db = tmp_path / "prices.db"
    monkeypatch.setattr(storage.connect, "__defaults__", (db,))
    monkeypatch.setattr(run, "PROBLEMS_FILE", tmp_path / "problems.md")
    monkeypatch.setattr(run, "DEBUG_DIR", tmp_path / "debug")
    from scraper.platforms.base import remember_page
    def empty(url):
        remember_page(url, 200, "<html><body><h1>Checking your browser</h1></body></html>")
        return []
    monkeypatch.setitem(PLATFORMS, "camden", empty)
    monkeypatch.setitem(PLATFORMS, "jonah", lambda url: [])
    monkeypatch.setitem(PLATFORMS, "entrata", lambda url: [])
    monkeypatch.setitem(PLATFORMS, "simpson", lambda url: [])
    monkeypatch.setitem(PLATFORMS, "rentcast", lambda url: [])
    run.main([])
    assert "found 0 listings" in (tmp_path / "problems.md").read_text()
    saved = (tmp_path / "debug" / "camden-grandview.txt").read_text()
    assert "status: 200" in saved and "Checking your browser" in saved


def test_jonah_bond_on_mint():
    from scraper.platforms import jonah
    found = {l.plan: l for l in jonah.parse((FIX / "jonah_bond_on_mint.html").read_text())}
    assert set(found) == {"S1", "S2", "B4", "T1 (Study)"}          # S4 is "Contact Us" -> skipped
    assert (found["S1"].price, found["S1"].beds, found["S1"].sqft) == (1731, 0.0, 569)
    assert (found["T1 (Study)"].baths, found["T1 (Study)"].available) == (2.5, "Only 1 Left!")
    # the live page runs the card text together with no spaces
    squashed = jonah.parse("<p>View Floorplan S1 Studio1 bath569 - 591 sq. ft. Starting at $1,731</p>"
                           "<p>Virtual Tour View Floorplan T1 2 bed2.5 bathStudy 1509 sq. ft. Starting at $3,996 Only 1 Left!</p>")
    assert [(l.plan, l.baths, l.sqft) for l in squashed] == [("S1", 1.0, 569), ("T1 (Study)", 2.5, 1509)]
    assert jonah.floorplans_url("https://bondonmint.com") == "https://bondonmint.com/floorplans/"


def test_jonah_radius_template():
    from scraper.platforms import jonah
    found = {l.plan: l for l in jonah.parse((FIX / "jonah_radius.html").read_text())}
    assert "Podium - SB" not in found                                   # Contact Us -> skipped
    assert found["S1"].price == 1185                                    # base rent, not fee-inclusive total
    assert "total w/ fees $1,347.45-$1,664.45/mo" in found["S1"].available
    assert found["A1"].available.startswith("Only 1 left!")
    assert (found["Podium - 1A.1"].price, found["Podium - 1A.1"].beds) == (2204, 1.0)
    t = found["Tower - 1D (Private Garage)"]
    assert (t.price, t.sqft) == (3007, 962)
    assert found["B2.1"].sqft == 1150


def test_jonah_centro_noda_without_sqft():
    from scraper.platforms import jonah
    found = {l.plan: l for l in jonah.parse((FIX / "jonah_centro_noda.html").read_text())}
    assert set(found) == {"S1", "S1B+", "A2", "A10"}                     # S1B and B1 are "Contact Us"
    assert (found["S1"].price, found["S1"].beds, found["S1"].sqft) == (1169, 0.0, None)
    assert found["S1"].available == "Only 3 Left!"
    assert found["S1B+"].price == 1224


ENTRATA_TEXT = """FILTERED FOR
12/24/2026
Plan
List
Fav
Studio
1 Bedroom
2 Bedroom
3 Bedroom
4 Bedroom
A
Studio, 1 Bath
560 SqFt
Starting from
$1,687/month
Calculate
12mo lease
1 Available
B1
1 Bed, 1 Bath
790 SqFt
Starting from
$2,464/month
Calculate
12mo lease
3 Available
C2
2 Beds, 2.5 Baths
1,402 SqFt
Call for pricing
"""


def test_entrata_rows():
    from scraper.platforms import entrata
    found = {l.plan: l for l in entrata.parse_text(ENTRATA_TEXT)}
    assert set(found) == {"A", "B1"}                                  # C2 has no price
    a = found["A"]
    assert (a.price, a.beds, a.baths, a.sqft) == (1687, 0.0, 1.0, 560)
    assert a.available == "1 available · 12-mo lease"
    assert found["B1"].beds == 1.0


def test_simpson_units():
    from scraper.platforms import simpson
    found = {l.unit: l for l in simpson.parse((FIX / "simpson_silos.html").read_text())}
    assert set(found) == {"1208", "1304", "3310", "7208", "10417"}
    u = found["1208"]
    assert (u.plan, u.price, u.beds, u.sqft) == ("Avalon", 1455, 0.0, 596)        # base rent, not total
    assert u.available == "Avail. Now · total w/ fees $1,587-$2,022/mo"
    assert (found["3310"].plan, found["3310"].beds) == ("Calypso/Cabo", 1.0)
    assert (found["10417"].price, found["10417"].available) == (2412, "Now")     # no base rent shown -> total


def test_jonah_greystar_noda_cards():
    from scraper.platforms import jonah
    found = {l.plan: l for l in jonah.parse((FIX / "jonah_greystar_noda.html").read_text())}
    assert set(found) == {"S1", "A4-Den", "A4"}
    assert found["S1"].price == 1156 and found["A4-Den"].price == 1803
    assert "15-mo term" in found["A4"].available and found["A4"].available.startswith("Only 1 left!")


def test_camden_live_layout_and_nearby_section():
    found = {l.plan: l for l in camden.parse((FIX / "camden_live_2026.html").read_text())}
    assert set(found) == {"A2", "B1", "B3", "B6", "C1.2"}          # nearby-community cards ignored
    assert (found["B6"].price, found["B6"].beds, found["B6"].sqft, found["B6"].available) == (2309, 2.0, 1319, "12/26/2026")
    assert (found["C1.2"].beds, found["C1.2"].baths) == (3.0, 2.5)


def test_camden_page_as_github_received_it():
    # exact text from the 2026-12-24 GitHub run: "$" and the number are separate elements
    found = {l.plan: l for l in camden.parse((FIX / "camden_github_2026-12-24.html").read_text())}
    assert len(found) == 11
    assert {p for p, l in found.items() if l.beds == 2} == {"B1", "B3", "B6", "B5", "B9"}
    assert (found["B6"].price, found["B6"].sqft) == (2309, 1319)


def test_fetch_retries_then_succeeds(monkeypatch):
    import requests
    from scraper.platforms import base
    calls = []
    class Resp:
        status_code, text = 200, "<html>ok</html>"
        def raise_for_status(self): pass
    def fake_get(url, **kw):
        calls.append(url)
        if len(calls) < 3:
            raise requests.ConnectTimeout("timed out")
        return Resp()
    monkeypatch.setattr(base.requests, "get", fake_get)
    monkeypatch.setattr(base, "RETRY_WAITS", (0, 0))
    monkeypatch.setattr(base, "REQUEST_DELAY_SECONDS", 0)
    assert base.fetch("https://example.com") == "<html>ok</html>" and len(calls) == 3


RENTCAST_SAMPLE = [
    {"formattedAddress": "711 E Morehead St, Apt 913, Charlotte, NC 28202", "addressLine1": "711 E Morehead St",
     "addressLine2": "Apt 913", "bedrooms": 1, "bathrooms": 1, "squareFootage": 790, "price": 2464,
     "status": "Active", "daysOnMarket": 12},
    {"formattedAddress": "711 E Morehead St, Unit Main-1013, Charlotte, NC 28202", "addressLine1": "711 E Morehead St",
     "addressLine2": "Unit Main-1013", "bedrooms": 0, "bathrooms": 1, "squareFootage": 560, "price": 1687,
     "status": "Active"},
    {"addressLine1": "711 E Morehead St", "addressLine2": "Apt 1500", "bedrooms": 2, "price": 3400, "status": "Inactive"},
    {"addressLine1": "2120 Dunavant St", "addressLine2": "Apt 124", "bedrooms": 0, "price": 1713, "status": "Active"},
]


def _rentcast_env(tmp_path, monkeypatch, responses):
    from scraper import storage
    from scraper.platforms import rentcast
    db = tmp_path / "prices.db"
    monkeypatch.setattr(storage.connect, "__defaults__", (db,))
    monkeypatch.setenv("RENTCAST_API_KEY", "test-key")
    calls = []
    class Resp:
        def __init__(self, code, body): self.status_code, self._body, self.text = code, body, str(body)
        def json(self): return self._body
        def raise_for_status(self):
            if self.status_code >= 400: raise RuntimeError(self.status_code)
    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((params, headers))
        code, body = responses[min(len(calls) - 1, len(responses) - 1)]
        return Resp(code, body)
    monkeypatch.setattr(rentcast.requests, "get", fake_get)
    return rentcast, storage, db, calls


def test_rentcast_parses_and_filters(tmp_path, monkeypatch):
    rentcast, storage, db, calls = _rentcast_env(tmp_path, monkeypatch, [(200, RENTCAST_SAMPLE)])
    b = {"name": "Hanover Dilworth", "address": "711 E Morehead St, Charlotte, NC", "match": "711 E Morehead"}
    found = {l.unit: l for l in rentcast.scrape_building(b)}
    assert set(found) == {"913", "Main-1013"}                    # inactive + other-building rows dropped
    assert (found["913"].price, found["913"].beds, found["913"].sqft) == (2464, 1.0, 790)
    assert found["Main-1013"].plan == "Studio"
    assert calls[0][1]["X-Api-Key"] == "test-key" and calls[0][0]["address"].startswith("711 E Morehead")
    assert rentcast.requests_used(storage.connect(db)) == 1


def test_rentcast_hard_monthly_cap(tmp_path, monkeypatch):
    rentcast, storage, db, calls = _rentcast_env(tmp_path, monkeypatch, [(200, RENTCAST_SAMPLE)])
    monkeypatch.setattr(rentcast, "MONTHLY_REQUEST_CAP", 2)
    b = {"name": "Hanover Dilworth", "address": "711 E Morehead St, Charlotte, NC"}
    rentcast.scrape_building(b); rentcast.scrape_building(b)
    with pytest.raises(rentcast.QuotaReached):
        rentcast.scrape_building(b)
    assert len(calls) == 2                                       # third call never reached RentCast


def test_rentcast_errors_are_not_counted(tmp_path, monkeypatch):
    rentcast, storage, db, calls = _rentcast_env(tmp_path, monkeypatch, [(404, {"message": "not found"})])
    assert rentcast.scrape_building({"name": "X", "address": "1 Nowhere St"}) == []
    assert rentcast.requests_used(storage.connect(db)) == 0      # RentCast only bills HTTP 200


def test_rentcast_without_key_fails_clearly(tmp_path, monkeypatch):
    rentcast, storage, db, calls = _rentcast_env(tmp_path, monkeypatch, [(200, [])])
    monkeypatch.delenv("RENTCAST_API_KEY")
    with pytest.raises(RuntimeError, match="RENTCAST_API_KEY"):
        rentcast.scrape_building({"name": "X", "address": "1 A St"})
    assert calls == []
