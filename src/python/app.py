#!/usr/bin/env python3
"""Schengen Roaming - Python (Flask + SQLite) web app.
All rolling-window logic and all page rendering happen server-side in Python.
Run:  pip install flask && python app.py   (then open http://<computer-ip>:8000 on the iPhone)
"""
import json, os, re, sqlite3, struct, uuid, zlib
from datetime import date
from html import escape as E
from flask import Flask, Response, g, redirect, request

DB = os.environ.get("SR_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "schengen.db"))
app = Flask(__name__)

# ---------------------------------------------------------------- dates
def T():
    return date.fromisoformat(os.environ["SR_TODAY"]).toordinal() if os.environ.get("SR_TODAY") else date.today().toordinal()
D = lambda s: date.fromisoformat(s).toordinal()
F = lambda n: date.fromordinal(n).isoformat()
def dfmt():  # date format setting: "us" = MM/DD/YYYY (default), "int" = DD/MM/YYYY
    if "df" not in g.__dict__:
        v = setting("df", "us"); g.df = v if v in ("us", "int") else "us"
    return g.df
def L(n):
    d = date.fromordinal(n); return f"{d.day:02d}/{d.month:02d}/{d.year}" if dfmt() == "int" else f"{d.month:02d}/{d.day:02d}/{d.year}"
def Ls(n):
    d = date.fromordinal(n); return f"{d.day}/{d.month}" if dfmt() == "int" else f"{d.month}/{d.day}"
fmt_hint = lambda: "DD/MM/YYYY" if dfmt() == "int" else "MM/DD/YYYY"
def parse_date(t):
    t = (t or "").strip()
    if not t: return None
    try:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
        if m: y, mo, dd = map(int, m.groups())
        else:
            m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})", t)
            if not m: return None
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            mo, dd = (b, a) if dfmt() == "int" else (a, b); y += 2000 if y < 100 else 0
        return date(y, mo, dd).isoformat()
    except ValueError:
        return None

COUNTRIES = [x.split(" ", 1) for x in (
    "AT Austria,BE Belgium,BG Bulgaria,HR Croatia,CZ Czechia,DK Denmark,EE Estonia,FI Finland,FR France,"
    "DE Germany,GR Greece,HU Hungary,IS Iceland,IT Italy,LV Latvia,LI Liechtenstein,LT Lithuania,"
    "LU Luxembourg,MT Malta,NL Netherlands,NO Norway,PL Poland,PT Portugal,RO Romania,SK Slovakia,"
    "SI Slovenia,ES Spain,SE Sweden,CH Switzerland").split(",")]
FLAG_CSS = "https://cdn.jsdelivr.net/gh/lipis/flag-icons@7.3.2/css/flag-icons.min.css"   # lipis/flag-icons (MIT): .fi .fi-xx
CREDIT = ('<div class="cr">Flag icons: <a href="https://github.com/lipis/flag-icons" target="_blank" rel="noopener">flag-icons</a> (MIT)</div>')
def flag_css():  # Schengen-only flag-icons CSS built by build_flags.py (offline) - else the CDN stylesheet
    local = os.path.join(app.root_path, "static", "flag-icons", "flag-icons-schengen.css")
    return "/static/flag-icons/flag-icons-schengen.css" if os.path.exists(local) else FLAG_CSS

def flag_img(cc):  # round flag via flag-icons CSS classes; the emoji flag shows if the stylesheet cannot load
    return f'<span class="fc fi fis fi-{cc.lower()}"><b style="font-weight:400">{flag(cc)}</b></span>'
flag = lambda cc: "".join(chr(127397 + ord(c)) for c in cc)
cname = lambda cc: dict(COUNTRIES).get(cc, cc)

# ---------------------------------------------------------------- storage
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
        g.db.executescript(
            "CREATE TABLE IF NOT EXISTS trips(id TEXT PRIMARY KEY,name TEXT,entry_date TEXT,exit_date TEXT,"
            "entry_cc TEXT,exit_cc TEXT,locked INT DEFAULT 0,updated TEXT);"
            "CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);")
    return g.db

@app.teardown_appcontext
def _close(_):
    c = g.pop("db", None)
    if c: c.close()

trips = lambda: [dict(r) for r in db().execute("SELECT * FROM trips")]
def get_trip(i):
    r = db().execute("SELECT * FROM trips WHERE id=?", (i,)).fetchone(); return dict(r) if r else None
def setting(k, d):
    r = db().execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone(); return r[0] if r else d
def put(k, v):
    db().execute("REPLACE INTO settings VALUES(?,?)", (k, v)); db().commit()

# ---------------------------------------------------------------- Schengen maths: official rolling 90 / 180 rule
# EC short-stay calculator: for every day of presence count back 180 days (that day included); the days
# present in that period must not exceed 90. Entry AND exit day count as stay days. Days outside never
# "reset" the allowance - they simply stop being counted once they are more than 180 days old.
from bisect import bisect_left, bisect_right, insort
U = lambda lst, d: bisect_right(lst, d) - bisect_left(lst, d - 179)   # stay days in [d-179, d]
used = lambda s, d: U(sorted(s), d)

def trip_days(tr, skip=None):
    s = set()
    for t in tr:
        if t["id"] != skip: s.update(range(D(t["entry_date"]), D(t["exit_date"]) + 1))
    return s

def edges(tr, skip=None):
    return {D(t[k]) for t in tr if t["id"] != skip for k in ("entry_date", "exit_date")}

def day_info(s, d, lst=None):
    """(kind, count-down) for day d: trip day / ok (could stay) / no (adding d breaks 90-in-180 for d or any later stay)."""
    lst = lst if lst is not None else sorted(s)
    if d in s: return "trip", max(0, 91 - U(lst, d))
    l2 = lst[:]; insort(l2, d)
    if U(l2, d) > 90 or any(U(l2, x) > 90 for x in l2[bisect_right(l2, d):bisect_left(l2, d + 180)]): return "no", 0
    return "ok", 91 - U(l2, d)

def stay_from(s, d0):
    """Longest continuous stay starting on d0 that keeps every saved/planned stay legal -> (last day, {day: days used})."""
    h, last, cnt = set(s), d0 - 1, {}
    for d in range(d0, d0 + 760):
        if d in h:
            if used(h, d) > 90: break          # an already saved/planned stay that overstays: the legal stay ends the day before
        elif day_info(h, d)[0] == "no": break
        h.add(d); cnt[d] = used(h, d); last = d
    return last, cnt

def next90(s, st):  # a stay starting on st: count-down 90..1, then 0 on the first day you must be outside
    h, a = set(s), []
    for d in range(st, st + 400):
        h.add(d); u = used(h, d)
        if u > 90: a.append((d, 0)); break
        a.append((d, 91 - u))
    return a

def mark180(s, t0):  # first day on which every saved stay is older than 180 days -> the full 90 is available again
    if not used(s, t0): return 0
    return next((d for d in range(t0 + 1, t0 + 900) if not used(s, d)), 0)

single = lambda s, d: used(s, d) + (0 if d in s else 1)
cd = lambda r: 91 - r if r <= 90 else 0

def win_start(tr, anc):
    """EC rule: the 180-day period looks back from the entry/control date (anc) and starts at anc-179; the 90-day period starts at anc-89."""
    return anc - 179

def next_win(s, t0):
    """After the 90 accumulated days (stay until the latest exit) the following days are Ineligible Stay; a new
    180-day rolling window starts on the first eligible day. Returns last, nxt, countdown cells, #ineligible days."""
    last = stay_from(s, t0)[0]; s2 = s | set(range(t0, last + 1)); nxt = max(last + 1, t0)
    while (nxt in s2 or day_info(s2, nxt)[0] == "no") and nxt < last + 400: nxt += 1
    lst = stay_from(s2, nxt)[0]; nx = [(d, lst - d + 1) for d in range(nxt, lst + 1)] + [(lst + 1, 0)]
    inw = [d for d in s if t0 - 179 <= d <= t0]; refill = min(inw) + 180 if inw else 0   # oldest counted day stops counting 180 days after it
    return last, nxt, nx, sum(1 for d in range(last + 1, nxt) if d not in s), s2, refill

def plan_cls(P, tr):
    """Color/count for each calendar day while planning a trip (green eligible, yellow ineligible)."""
    t0, base = T(), trip_days(tr, P["id"]); eg, m18 = edges(tr, P["id"]), mark180(base, T())
    s = D(P["s"]) if P["s"] else 0; e = D(P["e"]) if P["e"] else 0
    full = None; red = 0; rem = {}; last = s - 1; bl = sorted(base)
    def dim(d):  # an unselected future day: could a stay start here without breaking this day or any later saved trip?
        if d in base: return "ok dim" if single(base, d) <= 90 else "no dim"
        return "ok dim" if day_info(base, d, bl)[0] == "ok" else "no dim"
    if s and e and e >= s:
        full = base | set(range(s, e + 1)); fl = sorted(full)
        red = next((d - 1 for d in range(s, e + 1) if U(fl, d) > 90), 0)
        broken = [x for x in fl if x > e and U(fl, x) > 90]      # later saved days this plan would push over 90
    elif s: last, rem = stay_from(base, s)
    else: last = stay_from(base, t0)[0]
    def f(d):
        c, n = [], ""
        if full is not None:
            r = single(full, d); n = cd(r)
            if s <= d <= e: c.append("ok" if r <= 90 and not any(d >= x - 179 for x in broken) else "yl")
            elif d >= t0: c.append(dim(d))
            if d == red: c.append("red")
        elif s:
            if d >= s:
                c.append("ok" if d <= last else "no"); n = 91 - rem[d] if d <= last else 0
                if d == last: c.append("red")
            elif d >= t0:
                c.append(dim(d)); n = cd(single(base, d))
        elif d >= t0:
            c.append(dim(d)); n = cd(single(base, d))
            if d == last: c.append("red")
        if d == t0: c.append("tdy")
        if d == m18: c.append("or")
        if d >= t0 and d in base: c.append("ftd")
        if d >= t0 and d in eg: c.append("edge")
        if d in (s, e): c.append("sel")
        return " ".join(c), n
    return f

def plan_warn(P, tr):
    """Returns ('bad'|'ok'|'info'|'', html) - mirrors the EC calculator's planning / check messages."""
    if not P["s"]: return "", ""
    s = D(P["s"]); base = trip_days(tr, P["id"]); mx, _ = stay_from(base, s); lim = mx - s + 1
    until = f"up to <b>{lim}</b> day{'' if lim == 1 else 's'} (until {L(mx)})" if lim > 0 else "<b>no days</b>"
    if not P["e"] or D(P["e"]) < s: return "info", f'<div class="sb ok">Entry {L(s)}: stay allowed {until}.</div>'
    e = D(P["e"]); full = base | set(range(s, e + 1)); fl = sorted(full); peak = bad = 0
    for d in fl:
        if d < s: continue
        u = U(fl, d)
        if d <= e: peak = max(peak, u)
        if u > 90 and not bad and d <= e + 179: bad = d     # only windows that contain plan days; unrelated far-away trips don't matter
    if bad:
        return "bad", f'<div class="warn">&#9888;&#65039; Not eligible: more than 90 days inside the 180-day period ending {L(bad)}. From this entry date the stay may last {until}.</div>'
    return "ok", f'<div class="sb ok">&#9989; Eligible. Peak use in a rolling 180-day period: <b>{peak}/90</b> days (all your other trips counted). From this entry date the stay may last {until}.</div>'

# ---------------------------------------------------------------- HTML helpers
OK_COLORS = [['Light green','#b7ebc6'],['Light pink','#f7c6d9'],['Light orange','#ffd6a5']]   # default: light green
NO_COLORS = [['Light purple','#d9c4f5'],['Light gray','#d5d9df'],['Light khaki','#ece3a5']]   # default: light purple
def pref(k):
    L = OK_COLORS if k == "ok" else NO_COLORS; v = setting(k, L[0][1])
    return v if any(v == h for _, h in L) else L[0][1]

LIGHT = "--bg:#f4f5f7;--card:#fff;--tx:#14171c;--mu:#6b7280;--ln:#e3e6ea;--ac:#2563eb"
DARK = "--bg:#0f1115;--card:#1a1d23;--tx:#eef0f3;--mu:#98a0ab;--ln:#2a2e36;--ac:#6ea0ff"
CSS = f"""
:root{{{LIGHT};box-sizing:border-box}}:root[data-t=dark]{{{DARK}}}
@media(prefers-color-scheme:dark){{:root[data-t=auto]{{{DARK}}}}}
*{{box-sizing:border-box;-webkit-tap-highlight-color:transparent}}
html,body{{height:100%;margin:0}}
body{{background:var(--bg);color:var(--tx);font:16px -apple-system,system-ui,sans-serif;display:flex;flex-direction:column}}
header{{display:flex;justify-content:space-between;align-items:center;padding:calc(10px + env(safe-area-inset-top,0px)) 16px 10px}}
header h1{{font-size:20px;margin:0}}a{{color:var(--ac);text-decoration:none}}
button,select,input{{font:inherit;color:inherit}}
.ib{{background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:6px 12px;color:var(--tx)}}
main{{flex:1;overflow-y:auto;padding:0 14px 16px}}
nav.tabs{{display:flex;background:var(--card);border-top:1px solid var(--ln);padding-bottom:env(safe-area-inset-bottom,0px)}}
nav.tabs a{{flex:1;text-align:center;padding:10px 0 8px;color:var(--mu);font-size:12px}}
nav.tabs a b{{display:block;font-size:20px}}nav.tabs a.on{{color:var(--ac);font-weight:600}}
.card{{background:var(--card);border:1px solid var(--ln);border-radius:16px;padding:14px;margin-bottom:12px}}
.seg{{display:flex;background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:3px;margin-bottom:12px}}
.seg a{{flex:1;text-align:center;padding:8px;border-radius:9px;color:var(--tx)}}.seg a.on{{background:var(--ac);color:#fff}}
.grid3{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:12px}}
.st{{background:var(--card);border:1px solid var(--ln);border-radius:14px;padding:10px;text-align:center}}
.st small{{display:block;color:var(--mu);font-size:11px}}.st b{{font-size:17px;display:block;margin-top:4px}}
.ch{{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}}
.nb{{background:none;border:0;font-size:26px;padding:0 12px;color:var(--ac)}}.nb:disabled,.nb.off{{opacity:.25;pointer-events:none}}
.cg{{display:grid;grid-template-columns:repeat(7,1fr);gap:3px;text-align:center}}
.cg i{{font-style:normal;color:var(--mu);font-size:12px;padding:2px}}
.d{{display:flex;flex-direction:column;align-items:center;justify-content:center;aspect-ratio:1;border-radius:10px;font-size:14px;line-height:1.1;text-decoration:none;border:0;background:none;padding:0}}
.d s{{font-size:9px;text-decoration:none;opacity:.75;min-height:10px}}
.d.ok{{background:var(--ok);color:#1f2933}}.d.no{{background:var(--no);color:#1f2933}}
.d.trip{{background:color-mix(in srgb,var(--ok) 70%,#000);color:#fff}}
.d.yl{{background:#fde047;color:#4a3500}}.d.dim{{opacity:.5}}
.d.ftd{{box-shadow:inset 0 0 0 3px var(--ac)}}.d.edge{{font-weight:900;font-size:16px}}
.d.tdy{{outline:2px solid var(--ac);outline-offset:-2px}}
.d.or{{box-shadow:inset 0 0 0 3px #f97316;border-radius:50%}}.d.red{{box-shadow:inset 0 0 0 3px #e11d48;border-radius:50%}}
.d.sel{{outline:3px solid var(--ac);outline-offset:-3px;font-weight:700}}
.lg{{display:flex;gap:12px;flex-wrap:wrap;font-size:12px;color:var(--mu);margin-top:10px}}
.lg span:before{{content:"";display:inline-block;width:11px;height:11px;border-radius:4px;margin-right:5px;vertical-align:-1px;background:var(--c)}}
.tlw{{overflow-x:auto;padding:6px 0 4px}}.tl{{position:relative;height:190px}}.tl div{{position:absolute}}
.bar{{top:30px;height:26px;border-radius:6px}}.tk{{top:62px;font-size:10px;color:var(--mu);border-left:1px solid var(--ln);padding-left:3px;height:26px}}
.td{{top:14px;bottom:0;width:2px;background:#e11d48}}
.sb{{border-radius:12px;padding:12px;background:color-mix(in srgb,var(--no) 55%,var(--card));margin-top:6px}}
.sb.ok{{background:color-mix(in srgb,var(--ok) 60%,var(--card))}}
label{{display:block;font-size:12px;color:var(--mu);margin:10px 0 4px}}
input[type=text],input[type=date],select{{width:100%;padding:10px;border-radius:10px;border:1px solid var(--ln);background:var(--bg)}}
input[type=color]{{width:100%;height:42px;border-radius:10px;border:1px solid var(--ln);background:var(--bg)}}
.dpf{{display:flex;gap:6px;align-items:center;min-width:0}}.dpf input[type=text]{{flex:1;min-width:0;padding-left:10px;padding-right:4px;font-size:15px}}.dpw{{position:relative;flex:none;width:40px;height:40px;display:inline-flex;align-items:center;justify-content:center;border:1px solid var(--ln);border-radius:10px;background:var(--card);font-size:18px}}.dpw.off{{opacity:.45}}.dpw input{{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer;border:0;padding:0;margin:0}}
.row{{display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.pri{{width:100%;background:var(--ac);color:#fff;border:0;border-radius:12px;padding:13px;margin-top:12px;font-weight:600}}
.sec{{width:100%;background:none;border:1px solid var(--ln);border-radius:12px;padding:11px;margin-top:8px}}
.warn{{background:#e11d4820;color:#e11d48;border-radius:10px;padding:8px 10px;margin-top:10px;font-size:13px}}
.h{{display:flex;gap:10px;align-items:flex-start;cursor:pointer}}.h .m{{flex:1}}
.h h3{{margin:0 0 3px;font-size:16px}}.h p{{margin:2px 0;font-size:13px;color:var(--mu)}}
.chip{{display:inline-block;font-size:11px;border-radius:8px;padding:2px 7px;background:var(--ok);color:#1f2933;margin-left:6px}}
.chip.na{{background:var(--no);color:#1f2933}}
.chip.p{{background:var(--no);color:#1f2933}}.chip.c{{background:var(--ac);color:#fff}}
.lk{{background:none;border:0;font-size:22px}}
span.fc.fi{{width:22px;height:22px;background-size:cover;background-position:center}}html.fiok .fc b{{display:none}}
.dd{{position:relative}}.dd summary{{list-style:none;cursor:pointer;display:flex;align-items:center;gap:2px;padding:8px 10px;border-radius:10px;border:1px solid var(--ln);background:var(--bg)}}
.dd summary::-webkit-details-marker{{display:none}}.dd.off summary{{opacity:.6;cursor:default}}
.ddl{{position:absolute;right:0;min-width:230px;top:46px;z-index:7;max-height:260px;overflow-y:auto;background:var(--card);border:1px solid var(--ln);border-radius:12px;box-shadow:0 8px 24px #0004;padding:4px}}
.ddl button{{display:flex;align-items:center;width:100%;text-align:left;background:none;border:0;padding:9px 10px;border-radius:8px;color:var(--tx);font-size:15px}}.ddl .sel{{background:color-mix(in srgb,var(--ac) 16%,transparent)}}
.h{{position:relative}}.mw{{position:relative}}.mn summary{{list-style:none;cursor:pointer;font-size:26px;line-height:1;padding:2px 8px;color:var(--mu)}}.mn summary::-webkit-details-marker{{display:none}}
.menu{{position:absolute;right:0;top:36px;z-index:6;background:var(--card);border:1px solid var(--ln);border-radius:12px;box-shadow:0 8px 24px #0004;min-width:160px;padding:4px}}
.menu button,.menu a{{display:block;width:100%;text-align:left;background:none;border:0;padding:12px;border-radius:8px;color:var(--tx);font-size:15px}}
.menu button:disabled{{opacity:.4}}.menu .dn{{color:#e11d48}}.menu form{{margin:0}}
.fc{{display:inline-flex;width:22px;height:22px;border-radius:50%;overflow:hidden;align-items:center;justify-content:center;font-size:16px;line-height:1;background-color:var(--bg);border:1px solid var(--ln);vertical-align:middle;margin-right:5px}}
.nx{{display:grid;grid-template-columns:repeat(10,1fr);gap:3px;text-align:center}}.nx div{{border-radius:7px;padding:3px 0}}
.nx small{{display:block;font-size:8px;opacity:.7}}.nx b{{font-size:12px}}
.nx .ok{{background:var(--ok);color:#1f2933}}.nx .no{{background:var(--no);color:#1f2933}}
.sws{{display:flex;gap:8px;flex-wrap:wrap}}.sw{{position:relative}}.sw input{{position:absolute;opacity:0}}.sw span{{display:flex;align-items:center;gap:6px;padding:8px 10px;border-radius:12px;border:2px solid var(--ln);background:var(--card);font-size:14px}}.sw input:checked+span{{border-color:var(--ac)}}.sw i{{width:20px;height:20px;border-radius:50%;border:1px solid #0003}}
.cr{{text-align:center;color:var(--mu);font-size:12px;margin:14px 0 4px}}.empty{{text-align:center;color:var(--mu);padding:30px}}
"""

def layout(body, tab, extra=""):
    th = setting("theme", "auto"); ok, no = pref("ok"), pref("no")
    tabs = "".join(f'<a href="{h}" class="{"on" if k == tab else ""}"><b>{i}</b>{n}</a>'
                   for k, h, i, n in (("cur", "/", "&#128197;", "Roaming Window"), ("trip", "/trip", "&#9992;&#65039;", "Trip"), ("his", "/history", "&#128450;", "History")))
    return (f'<!doctype html><html lang="en" data-t="{th}" style="--ok:{ok};--no:{no}"><head><meta charset="utf-8">'
            '<title>Schengen Roaming</title><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="Schengen Roaming"><meta name="color-scheme" content="light dark">'
            f'<link rel="apple-touch-icon" href="/icon.png"><link rel="stylesheet" href="{flag_css()}" onload="document.documentElement.classList.add(\'fiok\')"><style>{CSS}</style></head><body onclick="document.querySelectorAll(\'details.mn[open]\').forEach(d=>d.contains(event.target)||d.removeAttribute(\'open\'))">'
            '<header><h1>&#128706; Schengen Roaming</h1><a class="ib" href="/settings">&#9881;&#65038; Profile</a></header>'
            f'<main>{body}</main><nav class="tabs">{tabs}</nav>{extra}</body></html>')

def cal(mo, fn, minmo, nav, pick=False):
    t = date.fromordinal(T()); y, m = t.year + (t.month - 1 + mo) // 12, (t.month - 1 + mo) % 12 + 1
    first = date(y, m, 1); dim = (date(y + (m == 12), m % 12 + 1, 1) - first).days
    h = f'<div class="ch">{nav(-1, mo > minmo)}<b>{first:%B %Y}</b>{nav(1, mo < 23)}</div><div class="cg">' + "".join(f"<i>{x}</i>" for x in "MTWTFSS") + "<span></span>" * first.weekday()
    for i in range(dim):
        d = first.toordinal() + i; c, n = fn(d)
        h += (f'<button class="d {c}" name="pick" value="{d}">{i + 1}<s>{n}</s></button>' if pick
              else f'<u class="d {c}">{i + 1}<s>{n}</s></u>')
    return h + "</div>"

def swatch(*items):
    return '<div class="lg">' + "".join(f'<span style="--c:{c}">{t}</span>' for c, t in items) + "</div>"
DARKG = "color-mix(in srgb,var(--ok) 70%,#000)"

# ---------------------------------------------------------------- pages
@app.route("/")
def current():
    tr = trips(); s = trip_days(tr); t0 = T(); sub = request.args.get("sub", "sch"); cm = int(request.args.get("cm", 0))
    last = stay_from(s, t0)[0]; inS = t0 in s; left = max(0, last - t0 + 1); m180 = mark180(s, t0)
    _last, nxt, nx, ni, s2n, refill = next_win(s, t0); eN = nx[-1][0] - (0 if nx[-1][1] else 1)
    fut = min((t for t in tr if D(t["entry_date"]) > t0), key=lambda t: D(t["entry_date"]), default=None)
    anc = D(fut["entry_date"]) if fut else t0   # window anchor (EC): entry date of the next planned trip, else today
    ws = win_start(tr, anc); wcnt = sum(1 for d in s if ws <= d <= (anc - 1 if fut else anc))   # stays before the planned entry (as the EC counts them)
    note = (f'<br><span style="color:#f97316">&#128992; 180-day mark: <b>{L(m180)}</b></span> &ndash; every saved stay is now older than 180 days, so the full 90 days are available again. Before this date the allowance comes back gradually, one day for each old stay day that leaves the 180-day look-back.'
            if m180 else '<br><span style="color:#16a34a">&#128994; No stays in the last 180 days &ndash; the full 90 days are available now (planned trips still count on the days they happen).</span>')
    expl = (f'<div class="card" style="font-size:13px;color:var(--mu)">Current 180-day window, counted back from {"your next planned entry" if fut else "today"} like the EC calculator ({L(ws)} &ndash; {L(ws + 179)}; start of the 90-day period: {L(anc - 89)}): '
         f'<b style="color:var(--tx)">{wcnt} of 90 days used</b> {"before that entry" if fut else "(past + planned)"}.{f" Today ({L(t0)}): <b style='color:var(--tx)'>{used(s, t0)} of 90</b> used in the 180 days up to today." if fut else ""} Based on <b style="color:var(--tx)">{len(tr)} saved trip{"" if len(tr) == 1 else "s"}</b> '
         f'in History ({len(s)} days inside Schengen, past and planned). Entry and exit days count; days outside never reset the allowance.<br><b style="color:var(--tx)">Nothing resets when you leave.</b> The 180 days are counted backwards from each day you check, so the window slides and every stay day stops counting 180 days after it &ndash; your allowance comes back one day at a time.{" Next day refills on <b style=\"color:var(--tx)\">" + L(refill) + "</b>." if refill else ""}<br>If you use all 90 days (Latest exit {"now" if last < t0 else L(last)}) you cannot re-enter for <b style="color:var(--tx)">{ni}</b> days ({L(last + 1)} &ndash; {L(nxt - 1)}). Earliest next entry: <b style="color:var(--tx)">{L(nxt)}</b>, then a max consecutive stay of <b style="color:var(--tx)">{nx[0][1]}</b> days. Rule of thumb: 90 days in, 90 days out is always safe.{note}</div>')
    h = (f'<div class="grid3"><div class="st"><small>{"Must exit by" if inS else "Latest exit"}</small><b>{"Exit now" if last < t0 else L(last)}</b></div>'
         f'<div class="st"><small>Days left to stay</small><b>{left}</b></div><div class="st"><small>Earliest next entry</small><b>{L(nxt)}</b></div></div>'
         f'<div class="seg"><a href="/?sub=sch" class="{"on" if sub == "sch" else ""}">Calendar</a><a href="/?sub=tl" class="{"on" if sub == "tl" else ""}">Timeline</a></div>')
    if sub == "sch":
        eg, mn, mx = edges(tr), min(s, default=0), max(s, default=0)
        def f(d):
            c = ["tdy"] if d == t0 else []
            if d < t0:
                return " ".join(c + (["trip"] if d in s else [])), (max(0, 91 - used(s, d)) if d in s else "")
            k, n = day_info(s, d); kk = "ok" if k == "trip" else k
            c.append(kk)
            if d in s: c.append("ftd")
            if d in eg: c.append("edge")
            if d not in s and s and mn < d < mx and not (m180 and d >= m180): n = ""
            if d == m180: c.append("or")
            if d == last: c.append("red")
            return " ".join(c), n
        nav = lambda dl, en: f'<a class="nb {"" if en else "off"}" href="/?sub=sch&cm={cm + dl}">{"‹" if dl < 0 else "›"}</a>'
        h += '<div class="card">' + cal(cm, f, -24, nav) + swatch(
            (DARKG, "Past trip"), ("var(--ok)", "Eligible Stay incl. saved future trips (90 &rarr; 1)"), ("var(--no)", "Ineligible Stay (0)"),
            ("var(--ac)", "Saved future trip (bold = entry/exit)"), ("#e11d48", "Latest exit")) + "</div>" + expl
        return layout(h, "cur")
    lst = sorted(s); d0, N, px, b, runs = t0 - 180, 600, 4, "", []
    for d in range(d0, d0 + N):
        k = ("trip" if d in s else "") if d < t0 else day_info(s, d, lst)[0].replace("trip", "ft")
        if runs and runs[-1][0] == k: runs[-1][2] = d
        else: runs.append([k, d, d])
    col = {"trip": DARKG, "ok": "var(--ok)", "ft": "var(--ok)", "no": "var(--no)"}
    for k, a, z in runs:
        if k: b += f'<div class="bar" style="left:{(a - d0) * px}px;width:{(z - a + 1) * px}px;background:{col[k]};{"border:3px solid var(--ac);box-sizing:border-box;border-radius:4px" if k == "ft" else ""}"></div>'
    for t in tr:
        a = D(t["entry_date"])
        if D(t["exit_date"]) >= d0 and a < d0 + N:
            b += f'<div style="left:{(max(a, d0) - d0) * px}px;top:8px;font-size:10px;white-space:nowrap;color:var(--mu)">{E((t["name"] or "Trip")[:18])}</div>'
    for d in range(d0, d0 + N):
        dd = date.fromordinal(d)
        if dd.day == 1: b += f'<div class="tk" style="left:{(d - d0) * px}px">{dd:%b}/{dd:%y}</div>'
    wsd = max(ws, d0); wl, w1, ww = (wsd - d0) * px, (ws + 180 - wsd) * px, 180 * px   # current window: dotted dark-orange bracket, counted back from the next planned entry (EC rule)
    fs = ws + 180; fl = (fs - d0) * px                # future window: solid orange bracket, starts at the end of the Ineligible Stay
    ia = None
    for d in range(last + 1, nxt + 1):           # striped purple = Ineligible Stay after the 90 accumulated days
        inel = d < nxt and d not in s
        if inel and ia is None: ia = d
        if not inel and ia is not None:
            b += f'<div class="bar" title="Ineligible Stay {L(ia)} &ndash; {L(d - 1)} &middot; {d - ia} days total" style="left:{(ia - d0) * px}px;width:{(d - ia) * px}px;background:repeating-linear-gradient(135deg,var(--no) 0 5px,transparent 5px 9px);border:1px solid var(--no);box-sizing:border-box"></div>'; ia = None
    b += (f'<div title="{L(ws)} &ndash; {L(ws + 179)}" style="left:{wl}px;width:{w1}px;top:94px;height:10px;border:2px dotted #c2410c;border-top:none;box-sizing:border-box"></div>'
          f'<div style="left:{wl + w1 - 300}px;width:300px;top:107px;text-align:right;font-size:11px;line-height:14px;color:#c2410c">Current 180-day window<br>'
          f'{L(ws)} &ndash; {L(ws + 179)} &middot; {wcnt}/90 days used</div>'
          f'<div title="{L(fs)} &ndash; {L(fs + 179)}" style="left:{fl}px;width:{ww}px;top:142px;height:10px;border:2px solid #f97316;border-top:none;box-sizing:border-box"></div>'
          f'<div style="left:{fl + ww - 300}px;width:300px;top:155px;text-align:right;font-size:11px;line-height:14px;color:#f97316">Next 180-day window<br>'
          f'{L(fs)} &ndash; {L(fs + 179)} &middot; {sum(1 for d in s if fs <= d <= fs + 179)}/90 days used</div>')
    b += f'<div class="td" style="left:{(t0 - d0) * px}px"></div>'
    if m180 and m180 < d0 + N:
        b += f'<div class="td" style="left:{(m180 - d0) * px}px;background:#f97316"></div><div style="left:{(m180 - d0) * px + 4}px;top:0;font-size:10px;color:#f97316;white-space:nowrap">Full 90 days refilled &middot; {L(m180)}</div>'
    n90 = (f'<div class="card"><b>Then max consecutive stay (from the earliest next entry)</b><div style="font-size:13px;color:var(--mu);margin:4px 0 8px">{L(nxt)} &rarr; {L(eN)} &middot; '
           f'count <b style="color:var(--tx)">{nx[0][1]} &rarr; 0</b> (0 = Ineligible Stay)</div><div class="nx">'
           + "".join(f'<div class="{"ok" if n else "no"}"><small>{Ls(d)}</small><b>{n}</b></div>' for d, n in nx) + "</div></div>")
    h += (f'<div class="card"><b>Rolling 90-day allowance</b><div class="tlw" id="tlw"><div class="tl" style="width:{N * px}px">{b}</div></div>'
          + swatch((DARKG, "Past trips"), ("var(--ok)", "Eligible Stay incl. saved future trips"), ("var(--no)", "Ineligible Stay"), ("#e11d48", "Today"), ("#c2410c", "Current 180-day window (dotted bracket)"), ("#f97316", "Next 180-day window (solid bracket, follows the current one)"))
          + f'<div class="sb">&#9197; Earliest next entry <b>{L(nxt)}</b> (after the Ineligible Stay)<br><small>then max stay {nx[0][1]} days &middot; Latest exit {"now" if last < t0 else L(last)} &middot; Ineligible Stay {ni} days ({L(last + 1)} &ndash; {L(nxt - 1)}, striped)</small></div></div>{n90}')
    return layout(h, "cur", f'<script>document.getElementById("tlw").scrollLeft={(t0 - d0) * px - 120}</script>')

def blank(): return dict(id=None, name="", s=None, e=None, ec="FR", xc="FR", m=0)
def from_trip(t):
    s = D(t["entry_date"]); dt = date.fromordinal(s); n = date.fromordinal(T())
    return dict(id=t["id"], name=t["name"], s=t["entry_date"], e=t["exit_date"], ec=t["entry_cc"], xc=t["exit_cc"],
                m=max(-24, min(23, (dt.year - n.year) * 12 + dt.month - n.month)))

def dpick(field, iso, dis):  # calendar picker: native date input; its ISO value is copied into the text field, then the form posts
    return (f'<span class="dpw{" off" if dis else ""}" title="Pick from calendar">&#128197;<input type="date" aria-label="Pick date from calendar" value="{iso or ""}" min="2000-01-01" max="2100-12-31" {dis} '
            f'onclick="try{{this.showPicker()}}catch(e){{}}" onchange="if(this.value){{this.form.{field}.value=this.value;this.form.submit()}}"></span>')

def page_trip(P, note="", force=False):
    tr = trips(); sv = get_trip(P["id"]) if P["id"] else None; lk = bool(sv and sv["locked"]); dis = "disabled" if lk else ""
    fn = plan_cls(P, tr); kind, wh = plan_warn(P, tr)
    nav = lambda dl, en: f'<button class="nb" name="nav" value="{dl}" {"" if en else "disabled"}>{"‹" if dl < 0 else "›"}</button>'
    def dd(field, v):  # custom dropdown listing all 29 Schengen countries with round flag icons
        head = f'{flag_img(v)}<span style="flex:1">{cname(v)}</span><span>&#9662;</span>'
        if lk: return f'<div class="dd off"><summary style="display:flex;align-items:center">{head}</summary></div>'
        items = "".join(f'<button name="set{field}" value="{c}" class="{"sel" if c == v else ""}">{flag_img(c)}{n}</button>' for c, n in COUNTRIES)
        return f'<details class="dd"><summary>{head}</summary><div class="ddl">{items}</div><input type="hidden" name="{field}" value="{v}"></details>'

    days = (D(P["e"]) - D(P["s"]) + 1) if P["s"] and P["e"] and D(P["e"]) >= D(P["s"]) else (1 if P["s"] else 0)
    banner = (f'<div class="sb" style="display:flex;justify-content:space-between;align-items:center;gap:8px"><span>&#9999;&#65039; Saved trip &middot; '
              f'{"&#128274; Locked &ndash; read-only" if lk else "&#128275; Unlocked &ndash; you can edit"}'
              f'{" &middot; edited " + L(D(sv["updated"])) if sv and sv["updated"] else ""}</span>'
              f'<button class="ib" name="act" value="lock">{"Unlock" if lk else "Lock"}</button></div>') if sv else ""
    buttons = ("<p style='color:var(--mu);font-size:13px'>Locked &ndash; tap Unlock above to edit.</p>" if lk else
               ('<button class="pri" name="act" value="force" style="background:#e11d48">Save anyway (exceeds 90/180)</button>' if force else
                '<button class="pri" name="act" value="save">Save to Trip History</button>')
               + ('<button class="sec" name="act" value="delete" style="color:#e11d48" onclick="return confirm(\'Delete this trip?\')">Delete this trip</button>' if sv else ""))
    body = (f'<form method="post" action="/trip"><button hidden name="act" value="refresh"></button>'
            f'<input type="hidden" name="id" value="{P["id"] or ""}"><input type="hidden" name="m" value="{P["m"]}">'
            f'<div class="card">{cal(P["m"], fn, -24 if P["id"] else 0, nav, pick=not lk)}'
            + swatch(("var(--ok)", "Eligible Stay"), ("#fde047", "Plan not eligible"), ("var(--no)", "Ineligible Stay"), ("#e11d48", "Must exit by"),
                     ("#f97316", "Full 90 days refilled"), ("var(--ac)", "Entry / exit")) + "</div>"
            f'<div class="card"><b>Trip Details</b>{banner}<label>Trip name</label>'
            f'<input type="text" name="name" value="{E(P["name"] or "", True)}" placeholder="e.g. Summer in Italy" {dis}>'
            f'<div class="st" style="margin-top:10px"><small>Total days in Schengen</small><b>{days}</b></div>'
            f'<label>Entry date &amp; country</label><div class="row">'
            f'<div class="dpf"><input type="text" name="ed" inputmode="numeric" autocomplete="off" placeholder="{fmt_hint()}" value="{L(D(P["s"])) if P["s"] else ""}" onchange="this.form.submit()" {dis}>{dpick("ed", P["s"], dis)}</div>'
            f'{dd("ec", P["ec"])}</div>'
            f'<label>Exit date &amp; country</label><div class="row">'
            f'<div class="dpf"><input type="text" name="xd" inputmode="numeric" autocomplete="off" placeholder="{fmt_hint()}" value="{L(D(P["e"])) if P["e"] else ""}" onchange="this.form.submit()" {dis}>{dpick("xd", P["e"], dis)}</div>'
            f'{dd("xc", P["xc"])}</div>'
            f'{"<div class=warn>" + note + "</div>" if note else ""}{wh}{buttons}'
            f'{"<button class=sec name=act value=new>New trip plan</button>" if sv else ""}</div></form>')
    return layout(body, "trip")

@app.route("/trip", methods=["GET", "POST"])
def trip():
    if request.method == "GET":
        t = get_trip(request.args.get("id", ""))
        return page_trip(from_trip(t) if t else blank())
    f = request.form; i = f.get("id") or None; sv = get_trip(i) if i else None; act = f.get("act", "refresh")
    if act == "new": return redirect("/trip")
    if sv and act == "lock":
        db().execute("UPDATE trips SET locked=1-locked WHERE id=?", (i,)); db().commit(); return redirect(f"/trip?id={i}")
    if sv and sv["locked"]: return page_trip(from_trip(sv))  # locked: no changes allowed
    if sv and act == "delete":
        db().execute("DELETE FROM trips WHERE id=?", (i,)); db().commit(); return redirect("/history")
    P = dict(id=i, name=f.get("name", ""), s=parse_date(f.get("ed")), e=parse_date(f.get("xd")), ec=f.get("ec", "FR"), xc=f.get("xc", "FR"), m=int(f.get("m") or 0))
    bad = any(f.get(n, "").strip() and parse_date(f.get(n)) is None for n in ("ed", "xd"))
    if bad: return page_trip(P, f"Please enter the dates as {fmt_hint()}.")
    if f.get("setec"): P["ec"] = P["xc"] = f["setec"]   # exit country follows the entry country
    if f.get("setxc"): P["xc"] = f["setxc"]
    if "nav" in f: P["m"] = max(-24 if i else 0, min(23, P["m"] + int(f["nav"])))
    if "pick" in f:
        d = int(f["pick"])
        if not P["s"] or P["e"]: P["s"], P["e"] = F(d), None
        elif d < D(P["s"]): P["s"] = F(d)
        else: P["e"] = F(d)
    if act in ("save", "force"):
        if not P["s"] or not P["e"] or D(P["e"]) < D(P["s"]): return page_trip(P, "Pick valid entry and exit dates.")
        if act == "save" and plan_warn(P, trips())[0] == "bad": return page_trip(P, "This plan would overstay the 90/180 rule.", force=True)
        i = i or uuid.uuid4().hex[:12]
        db().execute("REPLACE INTO trips VALUES(?,?,?,?,?,?,?,?)", (i, P["name"] or "Untitled trip", P["s"], P["e"], P["ec"], P["xc"], 0, F(T())))
        db().commit(); return redirect("/history")
    return page_trip(P)

@app.route("/export")
def export():
    data = dict(app="Schengen Roaming", version="1.3.1", settings=dict(df=dfmt(), theme=setting("theme", "auto"), ok=pref("ok"), no=pref("no")),
                trips=[dict(id=t["id"], name=t["name"], s=t["entry_date"], e=t["exit_date"], ec=t["entry_cc"], xc=t["exit_cc"], locked=bool(t["locked"]), upd=t["updated"]) for t in trips()])
    return Response(json.dumps(data, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="schengen-roaming-history-{F(T())}.json"'})

@app.route("/import", methods=["POST"])
def import_history():
    up = request.files.get("file")
    try: d = json.loads(up.read().decode("utf-8")) if up else None
    except (ValueError, UnicodeDecodeError): d = None
    lst = d if isinstance(d, list) else (d.get("trips") if isinstance(d, dict) else None)
    if not isinstance(lst, list): return redirect("/settings?msg=" + "This is not a valid history file.")
    add = upd = skip = 0; codes = {c for c, _ in COUNTRIES}
    for t in lst:
        try:
            s_, e_ = date.fromisoformat(t["s"]).isoformat(), date.fromisoformat(t["e"]).isoformat()
            if e_ < s_ or t["ec"] not in codes or t["xc"] not in codes: raise ValueError
        except (KeyError, TypeError, ValueError):
            skip += 1; continue
        tid = str(t.get("id") or uuid.uuid4().hex[:12]); cur = get_trip(tid); u = t.get("upd") or F(T())
        if cur is None or (cur["updated"] or "") <= u:
            db().execute("REPLACE INTO trips VALUES(?,?,?,?,?,?,?,?)", (tid, str(t.get("name") or "Untitled trip")[:60], s_, e_, t["ec"], t["xc"], int(bool(t.get("locked"))), u))
            if cur is None: add += 1
            else: upd += 1
        else: skip += 1
    db().commit()
    st = d.get("settings") if isinstance(d, dict) else None
    if isinstance(st, dict):
        if st.get("df") in ("us", "int"): put("df", st["df"])
        if st.get("theme") in ("auto", "light", "dark"): put("theme", st["theme"])
        for k, L_ in (("ok", OK_COLORS), ("no", NO_COLORS)):
            if st.get(k) in [h for _, h in L_]: put(k, st[k])
    return redirect(f"/settings?msg=Imported {add} new and {upd} updated trips" + (f", {skip} skipped" if skip else "") + ".")

@app.route("/lock/<i>", methods=["POST"])
def lock(i):
    db().execute("UPDATE trips SET locked=1-locked WHERE id=?", (i,)); db().commit(); return redirect("/history")

@app.route("/delete/<i>", methods=["POST"])
def delete(i):
    t = get_trip(i)  # locked trips cannot be deleted
    if t and not t["locked"]:
        db().execute("DELETE FROM trips WHERE id=?", (i,)); db().commit()
    return redirect("/history")

@app.route("/history")
def history():
    ts = sorted(trips(), key=lambda t: t["entry_date"], reverse=True); t0 = T()
    if not ts: return layout('<div class="empty">No trips yet.<br>Plan one in the Trip tab.</div>', "his")
    m = lambda cc: (f'<a onclick="event.stopPropagation()" href="https://www.google.com/maps/search/?api=1&query={cname(cc).replace(" ", "+")}+Schengen" '
                    f'target="_blank" rel="noopener">{flag_img(cc)}{cname(cc)}</a>')
    out = ""; every = trip_days(ts)
    for t in ts:
        a, z = D(t["entry_date"]), D(t["exit_date"]); st, lab = ("", "Past") if z < t0 else (("p", "Planned") if a > t0 else ("c", "Current"))
        ok = all(used(every, d) <= 90 for d in range(a, z + 1)); red = not ok and z >= t0
        out += (f'<div class="card h" onclick="location=\'/trip?id={t["id"]}\'"><div class="m"><h3><span style="{"color:#e11d48" if red else ""}">{E(t["name"] or "Untitled")}</span><span class="chip {"" if ok else "na"}">{lab}{"" if ok else " &middot; Ineligible Stay"}</span><span class="chip" style="background:var(--bg);color:var(--mu);border:1px solid var(--ln)">{"&#128274; Locked" if t["locked"] else "&#128275; Unlocked"}</span></h3>'
                f'<p>{L(a)} &rarr; {L(z)} &middot; <b>{z - a + 1} days</b></p><p>Check-in {m(t["entry_cc"])}</p><p>Check-out {m(t["exit_cc"])}</p>'
                f'{"<p>Last edited " + L(D(t["updated"])) + "</p>" if t["updated"] else ""}</div>'
                f'<div class="mw" onclick="event.stopPropagation()"><details class="mn"><summary aria-label="Options">&#8942;</summary><div class="menu">'
                f'<form method="post" action="/lock/{t["id"]}"><button>{"&#128275; Unlock" if t["locked"] else "&#128274; Lock"}</button></form>'
                f'<form method="post" action="/delete/{t["id"]}" onsubmit="return confirm(\'Delete this trip?\')"><button class="dn" {"disabled title=\'Unlock to delete\'" if t["locked"] else ""}>&#128465;&#65039; Delete</button></form>'
                f'<a href="/trip?id={t["id"]}">&#128065;&#65039; Show</a></div></details></div></div>')
    return layout(out, "his")

def sw(k, title, L):
    cur = pref(k)
    return (f'<label>{title}</label><div class="sws">' + "".join(
        f'<label class="sw"><input type="radio" name="{k}" value="{h}" {"checked" if h == cur else ""}><span><i style="background:{h}"></i>{n}</span></label>' for n, h in L) + "</div>")

@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        if request.form.get("theme") in ("auto", "light", "dark"): put("theme", request.form["theme"])
        if request.form.get("df") in ("us", "int"): put("df", request.form["df"])
        for k, L in (("ok", OK_COLORS), ("no", NO_COLORS)):
            if request.form.get(k) in [h for _, h in L]: put(k, request.form[k])
        return redirect("/settings")
    th = setting("theme", "auto"); sel = lambda v: "selected" if v == th else ""
    msg = request.args.get("msg", "")
    hist_card = ('<div class="card"><h2 style="margin-top:0">History file</h2><p style="color:var(--mu);font-size:13px;margin:0 0 10px">Your trips live in <code>schengen.db</code> next to app.py. '
                 'Save them to a .json file or load them back (also moves trips between devices).</p>'
                 '<a class="pri" style="display:block;text-align:center;margin-top:0" href="/export">Save history to file</a>'
                 '<form method="post" action="/import" enctype="multipart/form-data" style="margin-top:8px"><input type="file" name="file" accept=".json,application/json" required>'
                 '<button class="sec">Load history from file</button></form>' + (f'<div style="margin-top:8px;font-size:13px">{E(msg)}</div>' if msg else "") + '</div>')
    body = (hist_card + '<form method="post" class="card"><h2 style="margin-top:0">Profile settings</h2><label>App color scheme</label>'
            f'<select name="theme"><option value="auto" {sel("auto")}>Automatic</option><option value="light" {sel("light")}>Light</option><option value="dark" {sel("dark")}>Dark</option></select>'
            + '<label>Date format</label><div class="sws">' + "".join(f'<label class="sw"><input type="radio" name="df" value="{v}" {"checked" if v == dfmt() else ""}><span>{n}</span></label>' for v, n in (("us", "US &middot; MM/DD/YYYY"), ("int", "International &middot; DD/MM/YYYY"))) + "</div>"
            + sw("ok", "Eligible Stay color", OK_COLORS) + sw("no", "Ineligible Stay color", NO_COLORS) +
            '<button class="pri">Save settings</button><div class="cr">Schengen Roaming &middot; Version 1.3.1</div><div class="cr" style="margin-top:0">(c) 2026 by Code4Food with AI</div>' + CREDIT + '</form>')
    return layout(body, "")

@app.route("/icon.png")
def icon():
    n, rows = 180, b""
    for y in range(n):
        rows += b"\x00" + b"".join(b"\xff\xff\xff" if (x - n / 2) ** 2 + (y - n / 2) ** 2 < (n * .32) ** 2 else b"\x25\x63\xeb" for x in range(n))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(rows)) + ch(b"IEND", b"")
    return Response(png, mimetype="image/png")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=False)
