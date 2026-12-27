"""Flask edition: routes, date formats, history file round-trip, lock/delete rules, version."""
import json, re, unittest
from common import load_app, VERSION


def mk(c, name, s, e, **kw):
    r = c.post("/trip", data=dict(act="force", name=name, ed=s, xd=e, ec="FR", xc="DE", **kw)); assert r.status_code == 302, r.status_code


def tid(c):
    html = c.get("/history").get_data(as_text=True)
    return re.findall(r'/delete/([0-9a-f]{12})', html)


class Flask(unittest.TestCase):
    def setUp(self):
        self.m = load_app(); self.c = self.m.app.test_client()

    def test_pages_render(self):
        for p in ("/", "/trip", "/history", "/settings", "/icon.png"):
            self.assertEqual(self.c.get(p).status_code, 200, p)

    def test_version_everywhere(self):
        self.assertIn(f"Version {VERSION}", self.c.get("/settings").get_data(as_text=True))
        self.assertEqual(json.loads(self.c.get("/export").data)["version"], VERSION)

    def test_save_and_history(self):
        mk(self.c, "Spring", "03/01/2026", "03/20/2026")
        h = self.c.get("/history").get_data(as_text=True)
        self.assertIn("Spring", h); self.assertEqual(len(tid(self.c)), 1)

    def test_date_format_switch_and_validation(self):
        mk(self.c, "A", "03/01/2026", "03/20/2026")
        self.assertIn("03/01/2026", self.c.get("/history").get_data(as_text=True))
        self.c.post("/settings", data=dict(df="int"))
        h = self.c.get("/history").get_data(as_text=True)
        self.assertIn("01/03/2026", h)
        r = self.c.post("/trip", data=dict(act="save", ed="13/25/2026", xd="01/01/2026"))   # wrong for DD/MM -> message
        self.assertIn("DD/MM/YYYY", r.get_data(as_text=True))

    def test_lock_blocks_delete(self):
        mk(self.c, "L", "03/01/2026", "03/05/2026"); i = tid(self.c)[0]
        self.c.post(f"/lock/{i}"); self.c.post(f"/delete/{i}")
        self.assertEqual(len(tid(self.c)), 1, "locked trip must survive delete")
        self.c.post(f"/lock/{i}"); self.c.post(f"/delete/{i}")
        self.assertEqual(len(tid(self.c)), 0)

    def test_overstay_is_refused_unless_forced(self):
        r = self.c.post("/trip", data=dict(act="save", name="Long", ed="01/01/2026", xd="06/30/2026", ec="FR", xc="FR"))
        self.assertEqual(r.status_code, 200); self.assertIn("overstay", r.get_data(as_text=True))
        self.assertEqual(len(tid(self.c)), 0)

    def test_history_file_roundtrip(self):
        mk(self.c, "Keep", "03/01/2026", "03/05/2026"); i = tid(self.c)[0]; self.c.post(f"/lock/{i}")
        blob = self.c.get("/export").data
        m2 = load_app(); c2 = m2.app.test_client()
        import io
        r = c2.post("/import", data=dict(file=(io.BytesIO(blob), "h.json")), content_type="multipart/form-data", follow_redirects=True)
        self.assertIn("Imported 1 new", r.get_data(as_text=True))
        d2 = json.loads(c2.get("/export").data)
        self.assertEqual([(t["name"], t["s"], t["e"], t["locked"]) for t in d2["trips"]], [("Keep", "2026-03-01", "2026-03-05", True)])

    def test_bad_history_file(self):
        import io
        r = self.c.post("/import", data=dict(file=(io.BytesIO(b"not json"), "x.json")), content_type="multipart/form-data", follow_redirects=True)
        self.assertIn("not a valid history file", r.get_data(as_text=True))
        bad = json.dumps(dict(trips=[dict(s="2026-05-02", e="2026-05-01", ec="FR", xc="FR")])).encode()
        r = self.c.post("/import", data=dict(file=(io.BytesIO(bad), "x.json")), content_type="multipart/form-data", follow_redirects=True)
        self.assertIn("1 skipped", r.get_data(as_text=True))

    def test_window_matches_ec_calculator(self):             # EC: entry 07/11/26 after 15/06-01/09/26 -> 180 start 12/05/26, 90 start 10/08/26, 79 used
        mk(self.c, "T1", "06/15/2026", "09/01/2026"); mk(self.c, "Plan", "11/07/2026", "11/14/2026")
        h = self.c.get("/").get_data(as_text=True)
        for needle in ("05/12/2026", "11/07/2026", "start of the 90-day period: 08/10/2026", "79 of 90 days used</b> before that entry"):
            self.assertIn(needle, h, needle)

    def test_trip_calendar_picker_and_exit_country_follows_entry(self):
        h = self.c.get("/trip").get_data(as_text=True)
        self.assertEqual(h.count('type="date"'), 2, "one calendar picker per date field")
        r = self.c.post("/trip", data=dict(act="refresh", ed="2026-03-01", xd="03/05/2026", ec="FR", xc="FR", setec="IT"))   # ISO text as the picker writes it
        h = r.get_data(as_text=True)
        self.assertIn("03/01/2026", h); self.assertEqual(h.count('value="2026-03-01"'), 1)
        m = self.m
        self.assertIn("Italy", h.split("Entry date")[1].split("Exit date")[0]); self.assertIn("Italy", h.split("Exit date")[1])


if __name__ == "__main__":
    unittest.main()
