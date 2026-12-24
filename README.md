# Rent Tracker

Tracks listed apartment prices daily and shows the history on a phone-friendly dashboard.
Everything runs free on GitHub: no computer needs to stay on.

- **Daily scrape:** GitHub Actions runs every morning and saves prices to `data/prices.db` (SQLite).
- **Add a building from your phone:** open the dashboard, tap **+ Add building**, and fill in the name, URL and platform. It's added to `buildings.yaml` automatically and scraped right away. Only buildings on a platform with a coded module are accepted (currently: **Camden**, any camdenliving.com community; **Jonah**, sites built by Jonah Digital; **Entrata**, sites "Powered By: Entrata"; **Simpson**, simpsonpropertygroup.com communities).
- **Dashboard:** `docs/index.html`, served by GitHub Pages. You can filter by bedrooms and max price, and see price change since a plan was first seen, low/high, and a trend line.
- **Alerts:** if a building returns nothing or errors, the run opens a "Scraper needs attention" issue, and the GitHub app notifies you.

## Setup (one time, about 10 minutes)

1. **Create the repo.** On github.com: New repository, named `rent-tracker`. Make it **Public**; free GitHub Pages needs a public repo. Only publicly listed prices end up in it, and only you can add buildings.
2. **Add these files.** Either upload them (Add file → Upload files, then drag in the whole folder, including `.github`), or `git push` from a computer.
3. **Turn on the dashboard.** Settings → Pages → Source: *Deploy from a branch* → Branch `main`, folder `/docs` → Save.
   Your dashboard is at `https://<your-username>.github.io/rent-tracker/`.
4. **Let the bot save data.** Settings → Actions → General → Workflow permissions → **Read and write permissions** → Save.
5. **Do the first run.** Actions tab → *Scrape prices* → **Run workflow**. When it finishes (about 1 minute), open the dashboard.
6. **On your phone:** open the dashboard in Safari or Chrome → Share → **Add to Home Screen**. It now opens like an app.

Optional: create a label named `add-building` (Issues → Labels). The form works without it, but the label keeps things tidy.

## Day to day

| I want to… | Do this |
|---|---|
| Track a new complex | Dashboard → **+ Add building** → submit the form |
| Refresh prices now | Dashboard → **Run now** → Run workflow |
| Pause a building | Edit `buildings.yaml`, set `active: false` (history is kept) |
| See raw data | Download `data/prices.db` and open it with any SQLite viewer, or use `docs/data.json` |

## Adding support for another platform

Many complexes run on a few platforms (Camden, RentCafe/Yardi, Entrata, RealPage, Greystar).
One module per platform covers every building that uses it:

1. Copy `scraper/platforms/_template.py` to e.g. `rentcafe.py` and make `scrape(url)` return `Listing` objects.
2. Import it in `scraper/platforms/__init__.py`.
3. Add its name to the dropdown in `.github/ISSUE_TEMPLATE/add-building.yml`.

There's no catch-all scraper: a building whose platform has no module is turned away by the form, so you never get guessed or bad data.

## Run locally

```bash
pip install -r requirements.txt
python -m scraper.run          # scrape everything in buildings.yaml
python -m scraper.export       # rebuild docs/data.json
python -m pytest -q            # tests
```

## Being a good citizen

The scraper waits a few seconds between requests, runs once a day, and only reads public listing pages.
Check each site's terms of use before adding it, and keep the schedule modest.
