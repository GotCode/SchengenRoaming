"""Print the CHANGELOG section for the version in VERSION (used as the GitHub release notes)."""
import re, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
v = (root / "VERSION").read_text().strip()
m = re.search(rf"^## \[{re.escape(v)}\].*?(?=^## \[|\Z)", (root / "CHANGELOG.md").read_text(encoding="utf-8"), re.S | re.M)
if not m: raise SystemExit(f"No CHANGELOG section for {v}")
print(m.group(0).strip())
