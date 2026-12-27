# Releasing
1. Update `CHANGELOG.md` (new `## [x.y.z] - date` section) and `VERSION`; replace the old version string in README, ARCHITECTURE, `src/web`, `src/python`.
2. `python tools/build.py --no-zip && python ci/run_ci.py` must end **GREEN**.
3. Commit and push to `main`. `ci.yml` runs the same checks; `pages.yml` publishes `docs/` to GitHub Pages (Settings > Pages > Source: GitHub Actions).
4. Tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`. `release.yml` verifies tag == `VERSION`, re-runs CI, builds the zips and creates the GitHub Release from the matching CHANGELOG section, attaching the web/PWA zip, the Windows Python zip, the source zip and the offline HTML.
5. Pick a licence (`LICENSE`) before making the repository public; none is set (see `THIRD_PARTY_NOTICES.md`).
