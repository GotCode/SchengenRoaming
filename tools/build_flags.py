#!/usr/bin/env python3
"""Parse lipis/flag-icons (MIT) down to the 29 Schengen countries and wire it into Schengen Roaming.

Input : the npm package   node_modules/flag-icons/css/flag-icons.min.css + flags/1x1|4x3/*.svg
        (npm install flag-icons)  - or, when files are missing, they are downloaded from jsDelivr (flag-icons@7.3.2).
Output: --static DIR            Python app: Schengen-only CSS + the 29 SVGs  -> static/flag-icons/  (served by Flask)
        --standalone IN OUT     web app: copy of the HTML with the Schengen CSS inlined and every SVG embedded as a
                                data: URI -> works fully offline and on locked-down hosts (no CDN, no extra files).
Usage : python build_flags.py --static static/flag-icons
        python build_flags.py --standalone ../schengen-roaming.html ../schengen-roaming-offline.html
Options: --src node_modules/flag-icons   (package folder)   --all-ratios (keep 4x3 as well as the square 1x1 flags)
"""
import argparse, base64, os, re, shutil, urllib.request

SCHENGEN = "at be bg hr cz dk ee fi fr de gr hu is it lv li lt lu mt nl no pl pt ro sk si es se ch".split()
CDN = "https://cdn.jsdelivr.net/gh/lipis/flag-icons@7.3.2"
CODE = re.compile(r"\.fi-([a-z]{2}(?:-[a-z0-9]+)?)(?![\w-])")   # .fi-at  .fi-gb-eng  (not .fis / .fib)


def clean_svg(data):
    """Drop provenance <metadata> blobs (C2PA) and their namespace: pure bloat for a UI icon (was ~8 KB per flag)."""
    t = data.decode("utf-8") if isinstance(data, bytes) else data
    t = re.sub(r"\s*<metadata>.*?</metadata>", "", t, flags=re.S)
    t = re.sub(r'\s+xmlns:c2pa="[^"]*"', "", t)
    return t.encode("utf-8")


def ensure(src, ratios):
    for rel in ["css/flag-icons.min.css"] + [f"flags/{r}/{c}.svg" for c in SCHENGEN for r in ratios]:
        p = os.path.join(src, rel)
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            print("downloading", rel)
            urllib.request.urlretrieve(f"{CDN}/{rel}", p)


def parse(css, ratios):
    """Keep the shared base rules (.fi, .fis, .fib ...) and only the rules of the Schengen codes."""
    keep, dropped = [], set()
    for rule in re.findall(r"[^{}]+\{[^{}]*\}", css):          # flag-icons css is flat (no nested @media)
        sel = rule.split("{", 1)[0]
        codes = set(CODE.findall(sel))
        if not codes:
            keep.append(rule); continue                          # base rule
        if not all(c in SCHENGEN for c in codes):
            dropped |= codes; continue
        if "4x3" not in ratios and f"/4x3/" in rule: continue    # square-only build drops the 4x3 background
        keep.append(rule)
    return "".join(keep), dropped


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", default="node_modules/flag-icons")
    ap.add_argument("--static", metavar="DIR")
    ap.add_argument("--standalone", nargs=2, metavar=("IN_HTML", "OUT_HTML"))
    ap.add_argument("--all-ratios", action="store_true")
    a = ap.parse_args()
    ratios = ("1x1", "4x3") if a.all_ratios or a.static else ("1x1",)
    ensure(a.src, ratios)
    css, dropped = parse(open(os.path.join(a.src, "css/flag-icons.min.css"), encoding="utf-8").read(), ratios)
    print(f"parsed: kept base rules + {len(SCHENGEN)} Schengen countries, dropped {len(dropped)} other flags")
    if a.static:
        for r in ratios:
            os.makedirs(os.path.join(a.static, "flags", r), exist_ok=True)
            for c in SCHENGEN:
                open(os.path.join(a.static, "flags", r, f"{c}.svg"), "wb").write(clean_svg(open(os.path.join(a.src, "flags", r, f"{c}.svg"), "rb").read()))
        out = os.path.join(a.static, "flag-icons-schengen.css")
        open(out, "w", encoding="utf-8").write(css.replace("../flags/", "flags/"))
        print("wrote", out, f"({len(css)} bytes) + {len(SCHENGEN) * len(ratios)} svg files")
    if a.standalone:
        def embed(m):
            data = clean_svg(open(os.path.join(a.src, "flags", m.group(2), f"{m.group(3)}.svg"), "rb").read())
            return "url(data:image/svg+xml;base64,%s)" % base64.b64encode(data).decode()
        inline = re.sub(r"url\((['\"]?)\.\./flags/(1x1|4x3)/([a-z]{2})\.svg\1\)", embed, css)
        html = open(a.standalone[0], encoding="utf-8").read()
        lic = os.path.join(a.src, "LICENSE")   # MIT: keep the copyright notice with the embedded flags
        notice = "<!-- flag-icons (MIT)\n" + open(lic, encoding="utf-8").read().replace("--", "- -") + "\n-->\n" if os.path.exists(lic) else ""
        html, n = re.subn(r'<link rel="stylesheet" href="https://cdn\.jsdelivr\.net/gh/lipis/flag-icons[^>]*>',
                          lambda m: notice + "<style>" + inline + "</style><script>document.documentElement.classList.add('fiok')</script>", html, count=1)
        if not n: raise SystemExit("flag-icons <link> not found in the HTML")
        open(a.standalone[1], "w", encoding="utf-8").write(html)
        print("wrote", a.standalone[1], f"({len(html) // 1024} KB, flags embedded, no network needed)")
    if not (a.static or a.standalone): ap.print_help()


if __name__ == "__main__":
    main()
