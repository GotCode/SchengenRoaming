# Schengen Roaming · v1.3.0

Track your personal Schengen short-stay allowance — **90 days in any rolling 180** — with a calendar, a timeline, a trip planner
and a history. Installable on **iPhone/iPad** and **Windows**, works **offline**, and keeps all data **on your own device** (no account, no server).

*(c) 2026 by Code4Food with AI · flags: [flag-icons](https://github.com/lipis/flag-icons) (MIT)*

| Edition | What it is | Best for |
|---|---|---|
| **Web app / PWA** (`docs/`) | one static site, installable, offline | GitHub Pages, iPhone, Windows, Android |
| **Python edition** (`src/python/`) | Flask + SQLite, server-rendered | running on your own PC/NAS |
| **Offline HTML** (`dist/…-offline.html`) | the whole app in a single file | double-click on a PC, no install |

Details of design and technology: **[ARCHITECTURE.md](ARCHITECTURE.md)**.

---

## 1 · Publish on GitHub Pages

1. Create a repository (e.g. `schengen-roaming`) and push this folder to the `main` branch.
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.** (The workflow `.github/workflows/pages.yml` does the rest.)
   *Alternative without Actions:* Source = “Deploy from a branch”, branch `main`, folder `/docs`.
3. After the first run, the app is live at `https://<your-user>.github.io/<repo>/`.
   All paths are relative, so the project sub-path works without configuration.
4. Release packages: `git tag v1.3.0 && git push --tags` → `.github/workflows/release.yml` runs the CI and attaches the three
   downloads to a GitHub Release (the tag must equal the `VERSION` file).

## 2 · Install on iPhone / iPad (iOS 16.4+ recommended)

1. Open the Pages URL **in Safari** (other iOS browsers can add it too on iOS 16.4+, but Safari is the reference).
2. Tap **Share → Add to Home Screen → Add**.
3. Start it from the new “Schengen” icon: it opens full-screen and keeps working without a connection.

Your trips are stored in that home-screen app’s local storage. They don’t sync between devices, so use
**Profile → History file: save / load…** to back up or move them.

## 3 · Install on Windows

**A. As an app (recommended)** — open the Pages URL in **Edge** or **Chrome** → click the install icon in the address bar
(or **⋯ → Apps → Install this site as an app**). It gets a Start-menu entry, its own window and works offline.

**B. Python edition** — download `schengen-roaming-1.3.0-windows-python.zip`, unzip, double-click `run-windows.bat`
(needs Python 3.10+ from python.org; it creates a private `.venv`, installs Flask, starts the app on http://localhost:8000 and opens it).
Data is stored in `schengen.db` next to `app.py`.

**C. Single file** — download `schengen-roaming-1.3.0-offline.html` and open it in any browser.

## 4 · Develop, test, build

```text
pip install -r requirements-dev.txt && python -m playwright install chromium
python ci/run_ci.py            # full local CI (add --fast to skip the browser stage)
python tools/build.py          # regenerate docs/ and dist/*.zip from src/
python src/python/app.py       # run the Python edition (PORT=8000, SR_DB=path, SR_TODAY=YYYY-MM-DD for tests)
python -m http.server -d docs  # preview the PWA at http://localhost:8000
```

Bump the version: edit `VERSION`, update the two `Version x.y.z` strings and the export `version` fields in `src/`, add a
`## [x.y.z]` section to `CHANGELOG.md`; the CI **version** stage fails until everything agrees.

## The rule in one paragraph

For every day you are in Schengen, count your stay days in the 180 days ending that day (that day included); the count must never exceed 90.
Entry and exit days count. Days outside never “reset” anything — each stay day simply stops counting 180 days after it, so your allowance
comes back one day at a time. 90 days in followed by 90 days out is always safe.

> This app is a planning aid, not legal advice. Border authorities decide; verify with the official
> [EC short-stay calculator](https://home-affairs.ec.europa.eu/policies/schengen/border-crossing/short-stay-calculator_en).
# SchengenRoaming
