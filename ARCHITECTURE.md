# Schengen Roaming — Architecture & Technology Specification (v1.3.0)

## 1. Purpose and constraints
A personal tool that answers “how many Schengen days do I have left, and when can I come back?” using the official rolling
**90-in-180** rule. Constraints chosen up front: runs on iPhone and Windows, **no backend and no accounts**, works **offline**,
**no runtime third-party requests** (privacy + reliability), one maintainer, host for free on GitHub Pages.

## 2. System overview
```mermaid
flowchart LR
  subgraph Source[src/ + vendor/]
    W[src/web/schengen-roaming.html<br/>single-file vanilla JS app]
    PY[src/python/app.py<br/>Flask + SQLite edition]
    FL[vendor/flag-icons<br/>29 Schengen flags, MIT]
  end
  B[tools/build.py]
  W --> B; FL --> B
  B --> D[docs/  PWA site<br/>index.html · manifest · sw.js · icons]
  B --> Z[dist/ zips + offline.html]
  PY --> Z
  D --> GP[(GitHub Pages)]
  GP --> iOS[iPhone: Add to Home Screen]
  GP --> WIN[Windows: Edge/Chrome Install app]
  Z --> REL[(GitHub Release)]
```
Two editions share one specification of the rule, kept equal by tests (§7):
the **web edition** is the product; the **Python edition** is a server-rendered mirror for people who prefer running it locally.

## 3. Technology
| Layer | Choice | Why |
|---|---|---|
| UI (web) | Vanilla JS, template-string rendering, event delegation, CSS variables | no framework/build chain → a single file can be audited, cached and opened from disk |
| Storage (web) | `localStorage` key `sr1` (JSON state) | simple, synchronous, per-device; backed up via the history file |
| Offline/install | Web App Manifest + Service Worker (stale-while-revalidate, versioned cache) | installable on iOS/Windows/Android with no store |
| Flags | lipis/flag-icons 7.5.0 (MIT) parsed to 29 countries, SVGs embedded as `data:` URIs | no CDN, offline-safe; ~236 KB complete page |
| Python edition | Flask ≥ 3, SQLite (`trips`, `settings`) | zero-config local server, no ORM |
| Build | Python stdlib + Pillow (icons) | one `tools/build.py`; reproducible output (checked in CI) |
| Tests/CI | `unittest`, Playwright (headless Chromium), Node `--check`, GitHub Actions | the workflow only calls `ci/run_ci.py` — local = remote |

## 4. Domain model
*Trip* `{id, name, s, e, ec, xc, locked, upd}` — entry/exit ISO dates (both inclusive), entry/exit country (one of 29), lock flag, last-edited date.
*Settings* `{df: us|int, theme: auto|light|dark, ok: eligible color, no: ineligible color}`.
**History file** (`schengen-roaming-history-YYYY-MM-DD.json`): `{app, version, exported, settings, trips[]}`; import merges by trip id (newer `upd` wins) and skips invalid rows.

## 5. Rule engine (identical in JS and Python)
Days are integers (ordinal dates). A `stay set` holds every day present in Schengen (saved + planned trips).
- `used(set,d)` = |{x ∈ set : d−179 ≤ x ≤ d}|.
- `dayInfo(set,d)` → `trip` (in a trip; count-down `91−used`), `ok` (adding d keeps d **and every later stay** ≤ 90), or `no` (Ineligible Stay).
- `stayFrom(set,d0)` — longest continuous legal stay starting at d0. `nextWin` — latest exit, Ineligible-Stay stretch, earliest next entry.
- `winStart(anc)` — **EC rule**: the 180-day period looks back from the entry/control date `anc` (the next planned entry, else today): it starts at `anc−179` and the 90-day period at `anc−89`; days counted are those *before* a planned entry. The next window follows the current one (`anc+1 …`). Verified against the EC calculator (see tests `test_ec_*`). `mark180` — first day all stays are > 180 days old (“Full 90 days refilled”).
Nothing is ever “reset”: allowance returns day by day as stays age past 180 days.

## 6. UI structure
Bottom tabs **Roaming Window** (Calendar | Timeline), **Trip** (Trip Details editor), **History** (cards with ⋮ menu: Lock/Unlock, Delete, Show). Profile modal: color scheme, date format (US MM/DD/YYYY or International DD/MM/YYYY), Eligible/Ineligible colors, history file, version, credits. Destructive actions use an in-app dialog (`ask()`), because sandboxed hosts ignore `confirm()`. Locked trips are read-only and cannot be deleted.

## 7. Quality gates (`python ci/run_ci.py`)
| Stage | Verifies |
|---|---|
| version | `VERSION` = strings in web, Python, exports, built site, README, CHANGELOG |
| lint | all Python compiles (+pyflakes if present); workflow YAML parses |
| js | every inline script and `sw.js` pass `node --check` |
| unit | rule engine vs an independent **brute-force reference** on random histories; EC examples; Flask routes, date formats, lock/delete, history round-trip |
| build | `docs/` is rebuilt twice → byte-identical |
| drift | committed flag assets and `docs/` equal a fresh build of `src/` + `vendor/` |
| e2e | headless Chromium over HTTP: SW registers, offline reload works, manifest/icons valid, Profile shows version, delete/lock, date-format persistence, history file round-trip, **JS engine = Python engine**, sandboxed iframe loads without errors |
| package | zips built; contents checked; the packaged Python app is started and queried |
Not covered (needs real devices): iOS Safari install flow and Windows install prompt — see the manual checklist in §10.

## 8. Security & privacy
No backend, no analytics, no cookies, no secrets in the repo. All data stays in the browser (or the local SQLite file). The built page makes no third-party requests (a test asserts it); the only outbound links are user-clicked (Google Maps search, flag-icons credit). User-entered text is HTML-escaped before rendering. History-file import validates dates/countries and ignores unknown fields. Recommended hardening when you host it: keep Pages on HTTPS (default); optionally add a strict CSP via a `<meta>` tag once you no longer need inline scripts (the single-file design currently relies on inline script/style).
Python edition: binds `0.0.0.0` for LAN/phone testing — run it only on trusted networks; there is no authentication.

## 9. Release process
1. Change code in `src/`, add a CHANGELOG entry, bump `VERSION` + the version strings. 2. `python ci/run_ci.py` (green). 3. Commit `docs/` (generated). 4. Push to `main` → Pages deploys. 5. `git tag vX.Y.Z && git push --tags` → Release with zips.
Service-worker cache name embeds the version, so a new release installs a fresh cache and removes the old one; open apps update on the next launch/reload.

## 10. Manual device checklist (not automatable here)
iPhone: Safari → Share → Add to Home Screen → launch → airplane mode → app still opens → add trip → relaunch → trip persists → export history file.
Windows: Edge → Install app → launch from Start → disconnect network → opens → Profile shows 1.3.0.

## 11. Known limits and decisions
- localStorage can be cleared by the OS/browser under storage pressure or by “clear site data”; hence the history-file backup.
- Not legal advice; edge cases (e.g. visa categories, bilateral agreements, Bulgaria/Romania/Croatia transition details) are outside the model.
- Two engines (JS, Python) are intentionally duplicated; the cross-engine test prevents drift. Future option: one JS engine in Python via a shared spec file.
- No licence chosen yet (owner’s decision); third-party notices in `THIRD_PARTY_NOTICES.md`.

## Rule notes (1.3.0)
- Saved/planned days are validated like new ones: `stay_from`/`stayFrom` stop the day before a saved stay would exceed 90 in its own 180-day window.
- Trip calendar: a selected plan day is green only if the plan and every later saved day it affects stay at or under 90; otherwise it is shown as Ineligible.
- Warning scan is limited to the proposed exit + 179 days (later days cannot be affected beyond that).
- Web edition: `T` (today) is mutable; `newDay()` refreshes it at local midnight, on focus, on visibility change and on page show.
