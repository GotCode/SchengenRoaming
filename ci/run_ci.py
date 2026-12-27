#!/usr/bin/env python3
"""Local CI for Schengen Roaming. The GitHub Actions workflows run exactly this script.

    python ci/run_ci.py            all stages
    python ci/run_ci.py --fast     skip the browser (Playwright) stage
    python ci/run_ci.py --only unit,build

Stages: version, lint, js, unit, build, drift, e2e, package.   Exit code 0 = green. Writes ci/report.md.
Needs: Python 3.10+, `pip install -r requirements-dev.txt`, Node.js (JS syntax stage), `playwright install chromium` (e2e).
"""
import argparse, filecmp, glob, hashlib, io, json, os, py_compile, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
VERSION = open(P("VERSION")).read().strip()
PY = sys.executable


def sh(*cmd, cwd=ROOT, env=None, timeout=600):
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if r.returncode: raise AssertionError(f"{' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r.stdout + r.stderr


def tree_hash(root, skip=()):
    h = hashlib.sha256()
    for dp, dn, fn in sorted(os.walk(root)):
        dn.sort()
        for f in sorted(fn):
            if f in skip: continue
            full = os.path.join(dp, f); h.update(os.path.relpath(full, root).encode()); h.update(open(full, "rb").read())
    return h.hexdigest()


def st_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION), f"VERSION '{VERSION}' is not MAJOR.MINOR.PATCH"
    sh(PY, "-m", "unittest", "-q", "test_pwa.Pwa.test_versions_consistent", cwd=P("tests"))
    return f"VERSION={VERSION} consistent across web, python, export files, docs, README, CHANGELOG"


def st_lint():
    files = [f for pat in ("src/python/*.py", "tools/*.py", "ci/*.py", "tests/*.py") for f in glob.glob(P(pat))]
    for f in files: py_compile.compile(f, doraise=True)
    try:
        out = sh(PY, "-m", "pyflakes", *files); extra = " + pyflakes"
    except AssertionError as e:
        if "No module named pyflakes" in str(e): extra = " (pyflakes not installed, skipped)"
        else: raise
    try:
        import yaml
        wf = glob.glob(P(".github", "workflows", "*.yml"))
        for f in wf: assert "jobs" in yaml.safe_load(open(f)), f
        extra += f" + {len(wf)} workflow files parse"
    except ImportError: extra += " (pyyaml not installed, workflows unchecked)"
    return f"{len(files)} Python files compile{extra}"


def st_js():
    node = shutil.which("node")
    if not node: return "SKIP node not installed"
    n = 0
    for f in (P("src", "web", "schengen-roaming.html"), P("docs", "index.html")):
        html = open(f, encoding="utf-8").read()
        for i, body in enumerate(re.findall(r"<script>(.*?)</script>", html, flags=re.S)):
            tmp = os.path.join(tempfile.mkdtemp(), "s.js"); open(tmp, "w", encoding="utf-8").write(body)
            sh(node, "--check", tmp); n += 1
    sh(node, "--check", P("docs", "sw.js")); n += 1
    return f"{n} scripts pass node --check"


def st_unit():
    out = sh(PY, "-m", "unittest", "test_rules", "test_flask", "test_review_defects", cwd=P("tests"))
    return re.search(r"Ran \d+ tests?", out).group(0) + " (rules vs brute force, Flask routes, history file, lock/delete)"


def st_build():
    sh(PY, P("tools", "build.py"), "--no-zip"); a = tree_hash(P("docs"))
    sh(PY, P("tools", "build.py"), "--no-zip"); b = tree_hash(P("docs"))
    assert a == b, "build is not reproducible (docs/ differs between two builds)"
    return f"docs/ rebuilt twice, identical (sha {a[:10]})"


def st_drift():
    tmp = tempfile.mkdtemp()
    sh(PY, P("tools", "build_flags.py"), "--src", P("vendor", "flag-icons"), "--static", tmp)
    sys.path.insert(0, P("tools")); from build_flags import clean_svg     # compare normalised: some filesystems stamp provenance metadata into SVGs
    bad = []
    for dp, _, fn in os.walk(tmp):
        for f in fn:
            a_, b_ = os.path.join(dp, f), os.path.join(P("src", "python", "static", "flag-icons"), os.path.relpath(os.path.join(dp, f), tmp))
            if not os.path.exists(b_): bad.append(f); continue
            x, y = open(a_, "rb").read(), open(b_, "rb").read()
            if (clean_svg(x) != clean_svg(y)) if f.endswith(".svg") else (x != y): bad.append(f)
    assert not bad, f"src/python/static/flag-icons is stale vs vendor/: {bad[:5]} (run tools/build_flags.py --static ...)"
    # published site must equal a fresh build of src/
    before = tree_hash(P("docs")); sh(PY, P("tools", "build.py"), "--no-zip")
    assert before == tree_hash(P("docs")), "docs/ was stale relative to src/ - rebuild with `python tools/build.py` and commit"
    return "flag set and docs/ match src/ and vendor/"


def st_e2e():
    try: import playwright  # noqa
    except ImportError: return "SKIP playwright not installed"
    out = sh(PY, "-m", "unittest", "test_pwa", "test_e2e", cwd=P("tests"), timeout=900)
    return re.search(r"Ran \d+ tests?", out).group(0) + " (PWA files, offline reload, install metadata, delete/lock, date format, history file, JS=Python engine, sandboxed frame)"


def st_package():
    sh(PY, P("tools", "build.py"))
    pre = f"schengen-roaming-{VERSION}"; dist = P("dist")
    need = {f"{pre}-web-pwa.zip": ["schengen-roaming-web/index.html", "schengen-roaming-web/sw.js", "schengen-roaming-web/manifest.webmanifest", "schengen-roaming-web/icons/icon-512.png"],
            f"{pre}-windows-python.zip": ["schengen-roaming-python/app.py", "schengen-roaming-python/run-windows.bat", "schengen-roaming-python/requirements.txt", "schengen-roaming-python/static/flag-icons/flag-icons-schengen.css"]}
    for z, must in need.items():
        zf = zipfile.ZipFile(os.path.join(dist, z)); assert zf.testzip() is None
        names = set(zf.namelist())
        for m in must: assert m in names, f"{z} lacks {m}"
        assert not [n for n in names if n.endswith((".db", ".pyc")) or ".venv" in n], f"{z} contains junk"
    assert os.path.exists(os.path.join(dist, f"{pre}-offline.html"))
    # smoke-run the Windows/Python package exactly as a user would (without the venv step)
    tmp = tempfile.mkdtemp(); zipfile.ZipFile(os.path.join(dist, f"{pre}-windows-python.zip")).extractall(tmp)
    app = os.path.join(tmp, "schengen-roaming-python", "app.py")
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ, PORT=str(port), SR_DB=os.path.join(tmp, "smoke.db"))
    pr = subprocess.Popen([PY, "-I", app], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: html = urllib.request.urlopen(f"http://127.0.0.1:{port}/settings", timeout=1).read().decode(); break
            except Exception: time.sleep(.2)
        else: raise AssertionError("packaged Python app did not start")
        assert f"Version {VERSION}" in html
    finally: pr.terminate()
    return f"3 packages built and verified; packaged Python app started and served v{VERSION}"


STAGES = [("version", st_version), ("lint", st_lint), ("js", st_js), ("unit", st_unit), ("build", st_build), ("drift", st_drift), ("e2e", st_e2e), ("package", st_package)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--fast", action="store_true"); ap.add_argument("--only", default="")
    a = ap.parse_args(); only = set(filter(None, a.only.split(",")))
    rows, bad = [], 0
    print(f"Schengen Roaming {VERSION} - local CI\n")
    for name, fn in STAGES:
        if (only and name not in only) or (a.fast and name == "e2e"): continue
        t = time.time()
        try: msg = fn(); ok = not msg.startswith("SKIP")
        except Exception as e: msg, ok, bad = str(e), False, bad + 1
        tag = "PASS" if ok else ("SKIP" if msg.startswith("SKIP") else "FAIL")
        print(f"[{tag}] {name:8s} {time.time() - t:5.1f}s  {msg if tag != 'FAIL' else msg.splitlines()[0]}")
        if tag == "FAIL": print("       " + "\n       ".join(msg.splitlines()[1:12]))
        rows.append((name, tag, msg.splitlines()[0]))
    open(P("ci", "report.md"), "w").write(f"# CI report - v{VERSION}\n\n| stage | result | detail |\n|---|---|---|\n" + "\n".join(f"| {n} | {t} | {m} |" for n, t, m in rows) + "\n")
    print("\nRESULT:", "GREEN" if not bad else f"RED ({bad} failing stage(s))")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
