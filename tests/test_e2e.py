"""Headless-Chromium end-to-end tests of the built PWA (served over http like GitHub Pages)."""
import functools, http.server, json, os, random, tempfile, threading, unittest
from datetime import date, datetime
from playwright.sync_api import sync_playwright
from common import ROOT, VERSION, load_app

DOCS = os.path.join(ROOT, "docs")
M = load_app()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


def trip(i, name, s, e, locked=False):
    return dict(id=i, name=name, s=s, e=e, ec="FR", xc="DE", locked=locked, upd="2026-10-01")


class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        h = functools.partial(Quiet, directory=DOCS)
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}/"
        cls.pw = sync_playwright().start(); cls.br = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.br.close(); cls.pw.stop(); cls.srv.shutdown()

    def page(self, seed=None, ctx=None):
        ctx = ctx or self.br.new_context(accept_downloads=True, viewport=dict(width=420, height=860))
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.clock.set_fixed_time(datetime(2026, 10, 8, 12, 0))
        if seed is not None:
            pg.add_init_script(f"if(!sessionStorage.getItem('seeded')){{sessionStorage.setItem('seeded','1');localStorage.setItem('sr1',JSON.stringify({json.dumps(seed)}))}}")
        pg.goto(self.base); pg.wait_for_selector("#nav")
        return pg

    def setUp(self):
        self.errors = []

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_installable_and_offline(self):
        ctx = self.br.new_context(); pg = self.page(ctx=ctx)
        pg.evaluate("navigator.serviceWorker.ready.then(()=>1)")
        pg.wait_for_function("navigator.serviceWorker.controller||true")
        pg.reload(); pg.wait_for_function("!!navigator.serviceWorker.controller", timeout=10000)
        mf = pg.evaluate("fetch(document.querySelector('link[rel=manifest]').href).then(r=>r.json())")
        self.assertEqual(mf["name"], "Schengen Roaming")
        keys = pg.evaluate("caches.keys()"); self.assertIn(f"schengen-roaming-{VERSION}", keys)
        ctx.set_offline(True)
        pg.reload(); pg.wait_for_selector("#nav", timeout=10000)
        self.assertIn("Roaming Window", pg.inner_text("#nav"))
        ctx.set_offline(False); ctx.close()

    def test_version_in_profile_and_date_format(self):
        pg = self.page(dict(trips=[trip("a1", "March", "2026-03-01", "2026-03-05")], df="us", theme="auto", ok="", no="", tab="his", sub="sch", cm=0))
        pg.click("#gear"); self.assertIn(f"Version {VERSION}", pg.inner_text("#modal"))
        self.assertIn("(c) 2026 by Code4Food with AI", pg.inner_text("#modal"))
        pg.click("[data-df=int]"); pg.click("#cl")
        txt = pg.inner_text("#app"); self.assertIn("01/03/2026", txt); self.assertNotIn("03/01/2026", txt)
        pg.reload(); pg.wait_for_selector("#nav"); self.assertIn("01/03/2026", pg.inner_text("#app"))   # persisted

    def test_delete_via_menu_and_lock_protects(self):
        seed = dict(trips=[trip("a1", "Open", "2026-03-01", "2026-03-05"), trip("b2", "Locked", "2026-04-01", "2026-04-05", True)],
                    df="us", theme="auto", ok="", no="", tab="his", sub="sch", cm=0)
        pg = self.page(seed)
        pg.click('[data-menu="b2"]'); self.assertTrue(pg.is_disabled('[data-act="del:b2"]'), "Delete must be disabled while locked")
        self.assertEqual(pg.locator("#qok").count(), 0)
        pg.click('[data-menu="b2"]')
        pg.click('[data-menu="a1"]'); pg.click('[data-act="del:a1"]'); pg.click("#qok")
        self.assertNotIn("Open", pg.inner_text("#app")); self.assertIn("Locked", pg.inner_text("#app"))

    def test_history_file_roundtrip(self):
        seed = dict(trips=[trip("a1", "Keep me", "2026-03-01", "2026-03-05", True)], df="int", theme="auto", ok="", no="", tab="his", sub="sch", cm=0)
        pg = self.page(seed)
        pg.click("#gear"); pg.click("#hopen")
        with pg.expect_download() as dl: pg.click("#hx")
        path = os.path.join(tempfile.mkdtemp(), "h.json"); dl.value.save_as(path)
        with open(path, encoding="utf-8") as fh: data = json.load(fh)
        self.assertEqual(data["version"], VERSION)
        self.assertEqual((data["trips"][0]["name"], data["trips"][0]["locked"], data["settings"]["df"]), ("Keep me", True, "int"))
        pg.evaluate("localStorage.clear()"); pg.reload(); pg.wait_for_selector("#nav")
        self.assertNotIn("Keep me", pg.inner_text("#app"))
        pg.click("#gear"); pg.click("#hopen"); pg.set_input_files("#hf", path)
        pg.wait_for_function("document.querySelector('#hm') && document.querySelector('#hm').textContent.trim().length>0")   # the import is asynchronous: wait for its result message
        pg.keyboard.press("Escape")
        pg.evaluate("document.querySelector('#modal').innerHTML=''"); pg.click('[data-tab="his"]')
        self.assertIn("Keep me", pg.inner_text("#app"))

    def test_window_matches_ec_calculator(self):
        T1 = trip("a", "Trip 1", "2026-06-15", "2026-09-01")
        cases = [(datetime(2026, 10, 8, 12), [T1, trip("b", "Plan", "2026-11-07", "2026-11-14")], "12/05/2026 – 07/11/2026", "79 of 90", "10/08/2026"),
                 (datetime(2026, 12, 26, 12), [T1, trip("b", "Nov", "2026-11-07", "2026-11-14"), trip("c", "Apr", "2027-04-01", "2027-04-10")], "04/10/2026 – 01/04/2027", "8 of 90", "02/01/2027")]
        for day, trips, win, used, s90 in cases:
            ctx = self.br.new_context(viewport=dict(width=430, height=900)); pg = ctx.new_page(); pg.clock.set_fixed_time(day)
            seed = dict(trips=trips, df="int", theme="light", ok="", no="", tab="cur", sub="sch", cm=0)
            pg.add_init_script(f"localStorage.setItem('sr1',JSON.stringify({json.dumps(seed)}))"); pg.goto(self.base); pg.wait_for_selector("#nav")
            txt = pg.inner_text("#app")
            self.assertIn(win, txt); self.assertIn(used, txt); self.assertIn(f"start of the 90-day period: {s90}", txt)
            ctx.close()

    def test_trip_calendar_picker_and_country_sync(self):
        seed = dict(trips=[], df="us", theme="light", ok="", no="", tab="trip", sub="sch", cm=0)
        pg = self.page(seed)
        self.assertEqual(pg.locator('input[type=date]').count(), 2)
        pg.fill("#edp", "2026-11-07"); pg.dispatch_event("#edp", "change")
        self.assertEqual(pg.input_value("#ed"), "11/07/2026")
        pg.fill("#xdp", "2026-11-14"); pg.dispatch_event("#xdp", "change")
        self.assertEqual(pg.input_value("#xd"), "11/14/2026"); self.assertEqual(pg.input_value("#edp"), "2026-11-07")
        pg.click('[data-dd="ec"]'); pg.click('[data-pick="ec:IT"]')
        dd = pg.locator(".ddb").all_inner_texts(); self.assertTrue(all("Italy" in t for t in dd), dd)   # exit country follows entry
        pg.click('[data-dd="xc"]'); pg.click('[data-pick="xc:ES"]')                                       # exit can still differ
        self.assertIn("Spain", pg.locator(".ddb").nth(1).inner_text()); self.assertIn("Italy", pg.locator(".ddb").nth(0).inner_text())
        pg.fill("#edp", "2026-11-20"); pg.dispatch_event("#edp", "change")                               # entry after exit clears exit
        self.assertEqual(pg.input_value("#xd"), "")

    def _at(self, day, trips, tab="cur", sub="sch", df="int", install=False):
        ctx = self.br.new_context(viewport=dict(width=430, height=900)); pg = ctx.new_page()
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        (pg.clock.install if install else pg.clock.set_fixed_time)(time=day) if install else pg.clock.set_fixed_time(day)
        seed = dict(trips=trips, df=df, theme="light", ok="", no="", tab=tab, sub=sub, cm=0)
        pg.add_init_script(f"localStorage.setItem('sr1',JSON.stringify({json.dumps(seed)}))"); pg.goto(self.base); pg.wait_for_selector("#nav")
        return pg

    def test_review_1_exit_deadline_with_saved_overstay(self):
        pg = self._at(datetime(2026, 12, 26, 12), [trip("a", "Q4", "2026-10-01", "2026-12-31")])
        self.assertIn("Must exit by\n29/12/2026", pg.inner_text("#app"))          # day 91 would be 30 Dec

    def test_review_2_calendar_matches_warning(self):
        pg = self._at(datetime(2026, 12, 26, 12), [trip("a", "Later", "2026-12-27", "2027-03-26")], tab="trip", df="us")
        pg.fill("#edp", "2026-12-26"); pg.dispatch_event("#edp", "change"); pg.fill("#xdp", "2026-12-26"); pg.dispatch_event("#xdp", "change")
        self.assertIn("Not eligible", pg.inner_text("#app"))
        self.assertEqual(pg.locator(".cg u.sel.yl").count(), 1, "the proposed day must be shown as Ineligible, like the warning")

    def test_review_3_dashboard_uses_rolling_window(self):
        pg = self._at(datetime(2026, 12, 26, 12), [trip("a", "Spring", "2026-05-01", "2026-07-29")])
        txt = pg.inner_text("#app"); self.assertIn("30/06/2026 – 26/12/2026", txt); self.assertIn("30 of 90 days used", txt); self.assertNotIn("90 of 90 days used", txt)

    def test_review_4_unrelated_far_overstay_does_not_block(self):
        pg = self._at(datetime(2026, 12, 26, 12), [trip("f", "Far", "2028-01-01", "2028-04-09")], tab="trip", df="us")
        pg.fill("#edp", "2027-03-01"); pg.dispatch_event("#edp", "change"); pg.fill("#xdp", "2027-03-10"); pg.dispatch_event("#xdp", "change")
        self.assertIn("Eligible.", pg.inner_text("#app")); self.assertNotIn("Not eligible", pg.inner_text("#app"))

    def test_review_5_today_rolls_over_at_midnight(self):
        pg = self._at(datetime(2026, 12, 26, 23, 59, 50), [trip("a", "Spring", "2026-05-01", "2026-07-29")], install=True)
        self.assertEqual(pg.locator(".cg u.tdy").first.inner_text().split("\n")[0], "26")
        pg.clock.run_for(20000)                                                      # past midnight: no reload, no click
        self.assertEqual(pg.locator(".cg u.tdy").first.inner_text().split("\n")[0], "27")
        self.assertIn("27/12/2026", pg.inner_text("#app")) if "Today (" in pg.inner_text("#app") else None

    def test_js_engine_matches_python_engine(self):
        pg = self.page(); rng = random.Random(7); d0 = date(2026, 1, 1).toordinal(); n = 0
        for _ in range(40):
            s, d = set(), d0 + rng.randint(0, 60)
            for _ in range(rng.randint(1, 4)):
                k = rng.randint(1, 70); s |= set(range(d, d + k)); d += k + rng.randint(1, 80)
            if any(sum(1 for y in s if x - 179 <= y <= x) > 90 for x in s): continue
            probe = rng.sample(range(d0, d0 + 400), 8); lst = sorted(s)
            js = pg.evaluate("([s,p])=>{const S=new Set(s);return {u:p.map(d=>used(S,d)),k:p.map(d=>dayInfo(S,d).k),l:stayFrom(S,Math.max(...s)+5).last}}", [lst, probe])
            self.assertEqual(js["u"], [M.used(s, x) for x in probe])
            self.assertEqual(js["k"], [M.day_info(s, x)[0] for x in probe]); self.assertEqual(js["l"], M.stay_from(s, max(s) + 5)[0]); self.assertEqual(pg.evaluate("a=>winStart(a)", d0 + 100), M.win_start([], d0 + 100)); n += 1
        self.assertGreater(n, 15)

    def test_sandboxed_iframe_loads(self):                  # hosted-artifact style sandbox: no storage, no dialogs
        pg = self.br.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(self.base + "version.json")
        pg.set_content(f'<iframe sandbox="allow-scripts" style="width:420px;height:800px" src="{self.base}index.html"></iframe>')
        fr = pg.frame_locator("iframe"); fr.locator("#nav").wait_for(timeout=10000)
        fr.locator('[data-tab="trip"]').click(); self.assertGreater(fr.locator("#app").inner_text().__len__(), 20)
        self.assertEqual(errs, [])
        with open(os.path.join(ROOT, "src", "web", "schengen-roaming.html"), encoding="utf-8") as fh: src = fh.read()
        self.assertNotIn("confirm(", src.replace("// confirm()", "")); self.assertNotIn("alert(", src)
        pg.close()


if __name__ == "__main__":
    unittest.main()
