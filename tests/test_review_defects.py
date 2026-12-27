"""Regression tests for the review findings (validation cases supplied by the reviewer). Review date is fixed to 2026-12-26."""
import os, unittest
from datetime import date
from common import load_app

o = lambda y, m, d: date(y, m, d).toordinal()
F = lambda n: date.fromordinal(n).isoformat()
rng = lambda a, b: set(range(o(*a), o(*b) + 1))
tr = lambda i, a, b: dict(id=i, name=i, entry_date=F(o(*a)), exit_date=F(o(*b)), locked=0)
TODAY = o(2026, 12, 26)


class Defects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.M = load_app(); os.environ["SR_TODAY"] = "2026-12-26"

    def test1_exit_deadline_with_saved_overstay(self):
        s = rng((2026, 10, 1), (2026, 12, 31))                      # 92 saved days
        self.assertEqual(len(s), 92)
        last, _ = self.M.stay_from(s, TODAY)
        self.assertEqual(date.fromordinal(last), date(2026, 12, 29)) # 30 Dec would be day 91

    def test2_calendar_matches_warning(self):
        M = self.M
        later = [tr("L", (2026, 12, 27), (2027, 3, 26))]            # saved 90 days
        self.assertEqual(len(M.trip_days(later)), 90)
        P = dict(id=None, name="", s=F(TODAY), e=F(TODAY), ec="FR", xc="FR", m=0)
        with M.app.app_context():
            self.assertEqual(M.plan_warn(P, later)[0], "bad")
            cls = M.plan_cls(P, later)(TODAY)[0]
            self.assertIn("yl", cls); self.assertNotIn("ok", cls.split())
            # unselected future days that would break the later trip are Ineligible, not green
            free = M.plan_cls(dict(P, s=None, e=None), later)(o(2026, 12, 28 + 0) - 0)[0]
            self.assertIn("ftd", free)                                    # inside the saved trip: shown as a trip day
            before = M.plan_cls(dict(P, s=None, e=None), later)(TODAY)[0]
            self.assertIn("no dim", before)                               # 26 Dec would make 26 Mar the 91st day

    def test3_dashboard_usage_is_rolling_window(self):
        M = self.M
        s = rng((2026, 5, 1), (2026, 7, 29)); self.assertEqual(len(s), 90)
        self.assertEqual(M.win_start([], TODAY), o(2026, 6, 30))
        ws = M.win_start([], TODAY)
        self.assertEqual(sum(1 for d in s if ws <= d <= TODAY), 30)
        self.assertEqual(M.used(s, TODAY), 30)
        c = load_app().app.test_client(); os.environ["SR_TODAY"] = "2026-12-26"      # load_app() resets the clock
        c.post("/trip", data=dict(act="force", name="Spring", ed="05/01/2026", xd="07/29/2026", ec="FR", xc="FR"))
        h = c.get("/").get_data(as_text=True)
        self.assertIn("30 of 90 days used", h); self.assertNotIn("90 of 90 days used", h)

    def test4_unrelated_far_overstay_does_not_block(self):
        M = self.M
        far = [tr("F", (2028, 1, 1), (2028, 4, 9))]                 # 100-day saved overstay, two years away
        P = dict(id=None, name="", s="2027-03-01", e="2027-03-10", ec="FR", xc="FR", m=0)
        with M.app.app_context():
            self.assertEqual(M.plan_warn(P, far)[0], "ok")


if __name__ == "__main__":
    unittest.main()
