import datetime as dt
import unittest
from unittest import mock

import nightly


def q4(*pts):
    """‏(שניות שנותרו ברבע הרביעי, הפרש) → plays."""
    return [(4, t, d) for t, d in pts]


class Close(unittest.TestCase):
    def test_blowout(self):
        self.assertFalse(nightly.is_close(q4((300, 15), (120, 18), (0, 20))))

    def test_overtime(self):
        self.assertTrue(nightly.is_close(q4((300, 10), (0, 0)) + [(5, 0, 8)]))

    def test_small_final(self):
        self.assertTrue(nightly.is_close(q4((300, 12), (60, 9), (0, 3))))

    def test_lead_change_late(self):
        self.assertTrue(nightly.is_close(q4((300, 6), (100, 2), (50, -1), (0, 7))))

    def test_tight_last_three(self):
        self.assertTrue(nightly.is_close(q4((300, 10), (170, 5), (60, 4), (0, 6))))
        self.assertFalse(nightly.is_close(q4((300, 10), (170, 7), (60, 4), (0, 6))))

    def test_comeback(self):
        # ‏החוץ (הפרש חיובי = הבית מוביל) פיגר ב-14, חזר ל-2, והפסיד ב-9
        self.assertTrue(nightly.is_close(q4((600, 14), (200, 2), (100, 8), (0, 9))))
        self.assertTrue(nightly.is_close(q4((600, -13), (200, -3), (0, -10))))
        self.assertFalse(nightly.is_close(q4((600, 14), (200, 4), (0, 9))))

    def test_comeback_order(self):
        # ‏קודם צמוד ואחר כך בריחה: זה לא מהפך
        self.assertFalse(nightly.is_close(q4((700, 2), (300, 14), (0, 15))))

    def test_clock(self):
        self.assertEqual(nightly.seconds("4:05"), 245)
        self.assertEqual(nightly.seconds("45.3"), 45.3)


def ev(gid, home, away, hs, as_, state="post", completed=True, period=4, date="2026-11-19T00:00Z"):
    return {"id": gid, "date": date, "competitions": [{
        "status": {"period": period, "type": {"state": state, "completed": completed}},
        "competitors": [{"homeAway": "home", "score": str(hs), "team": {"abbreviation": home}},
                        {"homeAway": "away", "score": str(as_), "team": {"abbreviation": away}}]}]}


class Night(unittest.TestCase):
    def test_night_of(self):
        il = dt.timezone(dt.timedelta(hours=2))
        self.assertEqual(nightly.night_of(dt.datetime(2026, 11, 19, 7, 0, tzinfo=il)), dt.date(2026, 11, 18))
        self.assertEqual(nightly.night_of(dt.datetime(2026, 11, 19, 14, 30, tzinfo=il)), dt.date(2026, 11, 18))
        self.assertEqual(nightly.night_of(dt.datetime(2026, 11, 19, 15, 30, tzinfo=il)), dt.date(2026, 11, 19))

    def test_waits_for_last_game(self):
        self.assertIsNone(nightly.games_of({"events": [ev("1", "BOS", "DEN", 1, 2),
                                                       ev("2", "LAL", "SAC", 0, 0, state="in", completed=False)]}))

    def test_skips_portland_and_postponed(self):
        g = nightly.games_of({"events": [ev("1", "BOS", "DEN", 1, 2), ev("2", "POR", "UTAH", 1, 2),
                                         ev("3", "MIA", "NY", 0, 0, completed=False)]})
        self.assertEqual([x["id"] for x in g], ["1"])

    def test_texts(self):
        g = nightly.games_of({"events": [ev("1", "BOS", "DEN", 101, 99, period=5)]})
        name = lambda a: a
        self.assertEqual(nightly.pick_text(g, set(), name), "🏀 אין משחק מומלץ הלילה")
        self.assertNotRegex(nightly.pick_text(g, {"1"}, name), r"\d")
        r = nightly.results_text(g, name)
        head, hidden = r.split("<tg-spoiler>")
        self.assertNotRegex(head, r"\d")
        self.assertIn("הארכה", hidden)

    def test_phase(self):
        sent, saves = [], []
        board = {"events": [ev("1", "BOS", "DEN", 101, 99)]}
        summ = {"plays": [{"period": {"number": 4}, "clock": {"displayValue": "0.0"}, "homeScore": 101, "awayScore": 99}]}
        get = lambda url: summ if "summary" in url else (board if "20261118" in url else {"events": []})
        now = dt.datetime(2026, 11, 19, 6, 0, tzinfo=dt.timezone.utc)
        state = {"nightly": {"sent": []}}
        with mock.patch.object(nightly.tracker, "get_json", get), \
             mock.patch.object(nightly.tracker, "hold_until", lambda n: None):
            nightly.phase(state, now, lambda t, h: sent.append((t, h)), saves.append, lambda a: a)
            self.assertEqual(len(sent), 2)          # ‏הלילה של 18.11 (ה-17 בלי משחקים - נשמר בלי הודעה)
            nightly.phase(state, now, lambda t, h: sent.append((t, h)), saves.append, lambda a: a)
            self.assertEqual(len(sent), 2)          # ‏לא נשלח פעמיים
        self.assertIn("2026-11-18", state["nightly"]["sent"])

    def test_shabbat_holds(self):
        sent = []
        with mock.patch.object(nightly.tracker, "hold_until", lambda n: n):
            nightly.phase({"nightly": {"sent": []}}, dt.datetime(2026, 11, 21, 6, 0, tzinfo=dt.timezone.utc),
                          lambda t, h: sent.append(t), lambda s: None, lambda a: a)
        self.assertEqual(sent, [])


if __name__ == "__main__":
    unittest.main()
