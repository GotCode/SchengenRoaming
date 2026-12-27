# Changelog

## [1.3.1] - 2026-12-27
- CI fixes: pyflakes clean-up, a race in the history-import browser test, fuller failure output. No app behaviour change.
- Release workflow builds the GitHub release notes from the matching CHANGELOG section.

## [1.3.0] - 2026-12-27
- Rolling 90-day allowance: month labels now include the year (Jan/27).
- Ineligible Stay tooltip shows the total days.
- Rolling scale reduced to 80% (4 px per day instead of 5).

## [1.2.2] - 2026-12-27
- Removed the extra "180-day mark" legend entries from the Calendar and Timeline views (the explanation text still describes the mark).

## [1.2.1] - 2026-12-27
Fixes from the external review (all five findings reproduced; regression tests added for the reviewer's three validation cases).
- **Exit deadline**: an already saved stay that overstays no longer extends the latest exit. Saved days are validated too (1 Oct entry, saved exit 31 Dec -> latest exit 29 Dec, not 31 Dec).
- **Trip calendar vs warning**: a proposed stay that would push a later saved trip over 90 days is now shown as Ineligible (yellow), and unselected days that would break a later trip are shown dimmed Ineligible, so the calendar and the warning agree.
- **Unrelated far trips**: the warning only scans up to 180 days after the proposed exit, so a saved overstay years away no longer blocks a valid plan.
- **Stale "today"**: the web edition re-reads today's date at midnight and when the app regains focus or visibility.
- **Dashboard**: kept the EC-style window anchored on the next planned entry (deliberate, matches the EC calculator) and added a "Today: n of 90 used in the 180 days up to today" line; today's rolling usage for 1 May - 29 Jul stay on 26 Dec 2026 is 30/90.
- Tests: tests/test_review_defects.py and five browser tests for the review cases.

## [1.2.0] - 2026-12-27
- Trip Details: calendar picker next to the entry and exit date fields (native date picker; the typed field keeps the chosen date format).
- Picking the entry country also sets the exit country to the same one (the exit country can still be changed afterwards).
- Picking an entry date after the current exit date clears the exit date.

## [1.1.1] - 2026-12-27
- **Rule revised to match the EC short-stay calculator**: the current 180-day window is counted back from the next planned entry date
  (or today): it starts at entry - 179, and the 90-day period at entry - 89 (shown in the explanation). Previously the window started at the
  earliest contributing trip. Verified against the EC calculator for three cases (entry 07/11/26, control 14/11/26, entry 01/04/27).
- Tests: EC reference cases added (rule engine, UI text, JS = Python window start).

## [1.1.0] - 2026-12-26
- Installable PWA (manifest, offline service worker, real PNG icons incl. iOS touch icon) for GitHub Pages.
- Release packages: web/PWA zip, Windows/macOS/Linux Python edition with launcher scripts, standalone offline HTML.
- Local CI (`python ci/run_ci.py`) mirrored by GitHub Actions; version single-sourced from `VERSION`.
- Test suite: rule engine vs brute force, Flask routes, history file, PWA/offline/E2E in headless Chromium.
- Docs: architecture & technology spec, install guides for Windows and iOS.

## [1.0] - 2026-10
- Rolling 90/180 calendar + timeline, trips, history file save/load, date formats, colors, flags.
