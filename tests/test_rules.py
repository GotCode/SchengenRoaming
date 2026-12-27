"""Rolling 90/180 rule: Python engine vs. an independent brute-force reference + the documented examples."""
import random, unittest
from datetime import date
from common import load_app

M = load_app()
d0 = date(2026, 1, 1).toordinal()


def used_ref(s, d):                      # EC calculator: stay days in the 180 days ending on d (d included)
    return sum(1 for x in s if d - 179 <= x <= d)


def legal(s):
    return all(used_ref(s, x) <= 90 for x in s)


def rnd(rng):
    s, d = set(), d0 + rng.randint(0, 60)
    for _ in range(rng.randint(1, 5)):
        n = rng.randint(1, 80); s |= set(range(d, d + n)); d += n + rng.randint(1, 90)
    return s


class Rules(unittest.TestCase):
    def test_used_matches_reference(self):
        rng = random.Random(1)
        for _ in range(200):
            s = rnd(rng)
            for d in rng.sample(range(d0, d0 + 500), 20):
                self.assertEqual(M.used(s, d), used_ref(s, d))

    def test_day_info_matches_bruteforce(self):
        rng = random.Random(2); bad = 0
        for _ in range(120):
            s = rnd(rng)
            if not legal(s): continue
            for d in rng.sample(range(d0, d0 + 500), 12):
                if d in s: continue
                want = "ok" if legal(s | {d}) else "no"
                if M.day_info(s, d)[0] != want: bad += 1
        self.assertEqual(bad, 0)

    def test_stay_from_is_longest_legal_stay(self):
        rng = random.Random(3)
        for _ in range(60):
            s = rnd(rng)
            if not legal(s): continue
            d = max(s) + rng.randint(1, 120)
            last, _ = M.stay_from(s, d)
            ok = set(s) | set(range(d, last + 1))
            self.assertTrue(legal(ok), "stay must be legal")
            self.assertFalse(legal(ok | {last + 1}), "one more day must break the rule")

    def test_count_down_values(self):
        s = set(range(d0, d0 + 30))                       # 30 days used
        self.assertEqual(M.day_info(s, d0 + 29)[1], 91 - 30)
        full = set(range(d0, d0 + 90))
        self.assertEqual(M.day_info(full, d0 + 89)[1], 1)  # 90th day -> 1 left
        self.assertEqual(M.day_info(full, d0 + 90)[0], "no")  # 91st day is Ineligible

    def test_ec_example_staggered(self):                   # 30 in / 60 out / 30 in -> 60 used, 30 remaining
        a = set(range(d0, d0 + 30)); b = set(range(d0 + 90, d0 + 120))
        self.assertEqual(M.used(a | b, d0 + 119), 60)
        self.assertEqual(91 - M.used(a | b, d0 + 119), 31)  # next day would be the 61st

    def test_ec_example_90_then_leave(self):               # 90 consecutive days: cannot come back for 90 more
        s = set(range(d0, d0 + 90)); back = d0 + 90 + 89
        self.assertEqual(M.day_info(s, back)[0], "no")
        self.assertEqual(M.day_info(s, d0 + 180)[0], "ok")  # allowance returns once the first day is 180 days old

    def test_article_example(self):                        # enter 2026-02-01, leave 2026-05-01 (90 days) -> next entry 2026-07-31
        s = set(range(date(2026, 2, 1).toordinal(), date(2026, 5, 1).toordinal() + 1))
        self.assertEqual(len(s), 90)
        first_ok = next(d for d in range(max(s) + 1, max(s) + 400) if M.day_info(s, d)[0] == "ok")
        self.assertEqual(first_ok, date(2026, 7, 31).toordinal())

    def test_user_scenario(self):                          # trip 15 Jun-1 Sep 2026, plan 7-13 Nov, today 2026-10-08
        o = date.toordinal
        s = set(range(o(date(2026, 6, 15)), o(date(2026, 9, 1)) + 1)) | set(range(o(date(2026, 11, 7)), o(date(2026, 11, 13)) + 1))
        last, nxt, nx, ni, s2, refill = M.next_win(s, o(date(2026, 10, 8)))
        self.assertEqual(date.fromordinal(last), date(2026, 10, 11))      # latest exit
        self.assertEqual(date.fromordinal(nxt), date(2026, 12, 12))       # earliest next entry
        self.assertEqual(M.used(s2, last), 83)                              # 79 + 4 stay days
        self.assertEqual(M.used(s2, o(date(2026, 11, 13))), 90)          # + 7 planned days = full allowance

    def test_ec_reference_cases(self):
        """Values read from https://ec.europa.eu/assets/home/visa-calculator-2/calculator.htm (verified 2026-12-26)."""
        o = lambda y, m, d: date(y, m, d).toordinal()
        stays = set(range(o(2026, 6, 15), o(2026, 9, 1) + 1))                       # 79 days
        self.assertEqual(len(stays), 79)
        for entry, s90, s180 in [((2026, 11, 7), (2026, 8, 10), (2026, 5, 12)), ((2027, 4, 1), (2027, 1, 2), (2026, 10, 4))]:
            e = o(*entry)
            self.assertEqual(M.win_start([], e), o(*s180)); self.assertEqual(e - 89, o(*s90))
        # allowance from the entry date = longest legal continuous stay (EC "may be authorised for up to")
        e = o(2026, 11, 7); last, _ = M.stay_from(stays, e); self.assertEqual(last - e + 1, 11)                         # 17/11/26
        both = stays | set(range(o(2026, 11, 7), o(2026, 11, 14) + 1))
        e = o(2027, 4, 1); last, _ = M.stay_from(both, e); self.assertEqual(last - e + 1, 90)                           # EC: 90 days


if __name__ == "__main__":
    unittest.main()
