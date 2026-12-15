"""בדיקות לבוט הערוץ, בלי רשת. ‏כל המספרים כאן מומצאים."""
import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.pop("DENI_DRY", None)
import channel  # noqa: E402
import tracker  # noqa: E402

UTC = dt.timezone.utc


def game(tip="2026-10-28T03:00:00+00:00", home=False, abbr="LAL", gid="1", neutral=False, type_=2):
    return {"id": gid, "tip": dt.datetime.fromisoformat(tip), "home": home, "neutral": neutral,
            "type": type_, "us": {"id": "22", "abbr": "POR"}, "them": {"id": "13", "abbr": abbr}}


def summary(state="in", name="STATUS_IN_PROGRESS", completed=False, ours=58, theirs=61,
            periods=2, deni=None):
    comps = [
        {"team": {"id": "22"}, "score": str(ours), "linescores": [{}] * periods},
        {"team": {"id": "13"}, "score": str(theirs), "linescores": [{}] * periods},
    ]
    labels = ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO", "STL", "BLK", "OREB", "DREB", "PF", "+/-"]
    athletes = []
    if deni is not None:
        athletes.append({"athlete": {"id": tracker.PLAYER_ID}, **deni})
    return {
        "header": {"competitions": [{"competitors": comps,
                                     "status": {"type": {"state": state, "name": name, "completed": completed}}}]},
        "boxscore": {"players": [{"statistics": [{"labels": labels, "athletes": athletes}]}]},
    }


PLAYED = {"starter": True, "didNotPlay": False,
          "stats": ["17", "12", "5-9", "1-3", "1-2", "4", "3", "1", "1", "0", "1", "3", "2", "+5"]}
DNP = {"starter": False, "didNotPlay": True, "reason": "INJURY/ILLNESS - RIGHT ANKLE; SPRAIN", "stats": []}


class Times(unittest.TestCase):
    def test_preview_day_before_night_game(self):
        # ‏משחק ב-5:00 בלילה שבין שלישי לרביעי → פרסום ביום שלישי ב-12:00
        at = channel.preview_at(dt.datetime(2026, 10, 28, 3, 0, tzinfo=UTC))
        self.assertEqual(at.astimezone(channel.IL).strftime("%d %H:%M"), "27 12:00")

    def test_preview_evening_game_same_day(self):
        at = channel.preview_at(dt.datetime(2026, 11, 1, 19, 0, tzinfo=UTC))  # ‏21:00 בישראל
        self.assertEqual(at.astimezone(channel.IL).strftime("%d %H:%M"), "01 12:00")

    def test_preview_at_least_3h_before(self):
        tip = dt.datetime(2026, 11, 1, 11, 0, tzinfo=UTC)  # ‏13:00 בישראל
        self.assertEqual(channel.preview_at(tip), tip - dt.timedelta(hours=3))

    def test_when_word_and_clock(self):
        self.assertEqual(channel.when_word(dt.datetime(2026, 10, 28, 3, 0, tzinfo=UTC)), "הלילה")
        self.assertEqual(channel.when_word(dt.datetime(2026, 10, 31, 17, 0, tzinfo=UTC)), "הערב")
        self.assertEqual(channel.clock(dt.datetime(2026, 10, 28, 3, 0, tzinfo=UTC)), "5:00")
        self.assertEqual(channel.date_he(dt.datetime(2026, 10, 28, 3, 0, tzinfo=UTC)), "יום רביעי 28.10")

    def test_card_name(self):
        # ‏בטקסט «אצל הלייקרס», בתמונה רק «לייקרס».
        self.assertEqual(channel.card_name("LAL"), "לייקרס")
        self.assertEqual(channel.card_name("LAC"), "קליפרס")
        self.assertEqual(channel.card_name("POR"), "פורטלנד")


class Texts(unittest.TestCase):
    def test_opening_variants(self):
        self.assertEqual(channel.opening(game(home=False)), "פורטלנד ודני מתארחים הלילה (5:00) אצל הלייקרס🏀")
        self.assertEqual(channel.opening(game(home=True, abbr="NO")), "פורטלנד ודני מארחים הלילה (5:00) את ניו אורלינס🏀")
        self.assertIn("פוגשים", channel.opening(game(neutral=True)))

    def test_preview_regular(self):
        text = channel.preview_text(game(), "ספורט 5", ("Available", ""))
        self.assertEqual(text, "פורטלנד ודני מתארחים הלילה (5:00) אצל הלייקרס🏀\n\n"
                               "המשחק משודר בספורט 5🔥\n\nקישורים לשידור בתגובות🔗")

    def test_preview_doubt_and_headline(self):
        text = channel.preview_text(game(), "5MAX", ("Questionable", "Right Ankle; Sprain"), "משחק גורלי!")
        self.assertTrue(text.startswith("משחק גורלי!\n\n⚠️ דני מוגדר בספק למשחק (קרסול ימין)"))
        self.assertIn("משודר ב-5MAX", text)

    def test_preview_without_tv(self):
        self.assertNotIn("משודר", channel.preview_text(game(), "", ("Available", "")))

    def test_half(self):
        text = channel.half_text(game(), 58, 61, channel.deni_box(summary(deni=PLAYED)))
        self.assertEqual(text, "מחצית⏸️\n61-58 ללייקרס על פורטלנד\nדני עם\n12 נקודות\n4 ריבאונדים\n3 אסיסטים\nב-17 דקות")
        self.assertIn("62-58 לפורטלנד על הלייקרס", channel.half_text(game(), 62, 58, channel.deni_box(summary(deni=PLAYED))))
        self.assertIn("58-58, שוויון בין פורטלנד ללייקרס", channel.half_text(game(), 58, 58, channel.deni_box(summary(deni=PLAYED))))

    def test_final_win_ot_next(self):
        nxt = game(tip="2026-10-30T02:00:00+00:00", home=True, abbr="MEM", gid="2")
        text = channel.final_text(game(), 112, 108, 1, channel.deni_box(summary(deni=PLAYED)), nxt)
        self.assertEqual(text, "דני בניצחון 112-108 של פורטלנד על הלייקרס אחרי הארכה🔥\n"
                               "דני מסיים את המשחק עם\n12 נקודות\n4 מ-6 לשתיים\n1 מ-3 לשלוש\n1 מ-2 מהקו\n"
                               "4 ריבאונדים\n3 אסיסטים\n1 חטיפה\n1 איבוד\nב-17 דקות\n\n"
                               "משחק הבא בין חמישי לשישי (4:00) נגד ממפיס (בבית)")

    def test_next_game_evening(self):
        nxt = game(tip="2026-10-31T19:00:00+00:00", abbr="UTAH")  # ‏שבת 21:00
        self.assertEqual(channel.next_game_line(nxt), "משחק הבא בשבת (21:00) נגד יוטה (בחוץ)")

    def test_final_dnp(self):
        text = channel.final_text(game(), 100, 108, 0, channel.deni_box(summary(deni=DNP)), None)
        self.assertEqual(text, "פורטלנד מפסידה ללייקרס 108-100\nדני לא שיחק בגלל הפציעה בקרסול ימין")

    def test_final_win_without_deni(self):
        """‏20.11.26: «דני בניצחון...🔥» כשהוא לא שיחק, ו«החלטת המאמן» אף שהיה Out בגלל כף הרגל."""
        coach = channel.deni_box(summary(deni=dict(DNP, reason="COACH'S DECISION")))
        absent = channel.absence_line(coach, "Out", "Injury/Illness - Left Foot; Soreness")
        star = "הבולט בפורטלנד: שיידון שארפ עם 28 נקודות, 7 ריבאונדים ו-5 אסיסטים"
        text = channel.final_text(game(), 124, 114, 0, coach, None, None, absent, star)
        self.assertEqual(text, "פורטלנד מנצחת את הלייקרס 124-114\nדני לא שיחק בגלל הפציעה בכף רגל שמאל\n" + star)
        self.assertNotIn("🔥", text)

    def test_absence_reason_order(self):
        coach = {"reason": "COACH'S DECISION"}
        self.assertEqual(channel.absence_line(coach), "דני לא שיחק (החלטת המאמן)")   # ‏לא היה בדוח
        self.assertEqual(channel.absence_line(coach, "Questionable", ""), "דני לא שיחק")
        self.assertEqual(channel.absence_line({"reason": "LEFT FOOT"}), "דני לא שיחק בגלל הפציעה בכף רגל שמאל")
        self.assertEqual(channel.absence_line(None, "Out", "Illness"), "דני לא שיחק (מחלה)")
        self.assertEqual(channel.absence_line(None, "Out", "Personal Reasons"), "דני לא שיחק (סיבה אישית)")
        self.assertEqual(channel.absence_line(None), "דני לא שיחק")

    def test_standout(self):
        labels = ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO", "STL", "BLK", "OREB", "DREB", "PF", "+/-"]
        player = lambda pid, name, pts, three, reb, ast, stl="1", blk="0": {
            "athlete": {"id": pid, "displayName": name},
            "stats": ["30", pts, "9-15", three, "1-2", reb, ast, "1", stl, blk, "1", "3", "2", "+5"]}
        data = {"boxscore": {"players": [
            {"team": {"id": "13"}, "statistics": [{"labels": labels, "athletes": [player("1", "Rival", "40", "1-3", "5", "5")]}]},
            {"team": {"id": "22"}, "statistics": [{"labels": labels, "athletes": [
                {"athlete": {"id": tracker.PLAYER_ID}, "didNotPlay": True, "stats": []},
                player("4914336", "Shaedon Sharpe", "28", "5-9", "7", "5"),
                player("5105565", "Donovan Clingan", "14", "0-0", "15", "2", blk="4"),
                player("999", "New Guy", "8", "0-1", "2", "1")]}]}]}}
        self.assertEqual(channel.standout_line(data, game()),
                         "הבולט בפורטלנד: שיידון שארפ עם 28 נקודות, 7 ריבאונדים, 5 אסיסטים ו-5 שלשות")
        data["boxscore"]["players"][1]["statistics"][0]["athletes"][2] = player("5105565", "Donovan Clingan", "24", "0-0", "15", "2", blk="4")
        self.assertEqual(channel.standout_line(data, game()),
                         "הבולט בפורטלנד: דונובן קלינגן עם 24 נקודות, 15 ריבאונדים, 2 אסיסטים ו-4 חסימות (דאבל-דאבל)")
        self.assertEqual(channel.standout_line({"boxscore": {"players": []}}, game()), "")

    def test_status_updates(self):
        self.assertEqual(channel.status_update_text(game(), ("Available", "")), "✅ עדכון: דני כשיר וישחק הלילה!")
        self.assertEqual(channel.status_update_text(game(), ("Out", "Left Knee")), "❌ עדכון: דני לא ישחק הלילה (ברך שמאל)")


SPORT5 = """
<tr class="tr-header"><th colspan="4"><img src="x.svg" alt="ערוץ הספורט" /></th></tr>
<tr><td class="date"><div>01:30</div></td><td></td><td class="text">NBA: בוסטון - ברוקלין</td></tr>
<tr><td class="date"><div>05:00</div></td><td></td><td class="text">NBA: לוס אנג׳לס לייקרס - פורטלנד, עונה סדירה</td></tr>
<tr><td class="date"><div>12:40</div></td><td></td><td class="text">מעקבדיה: ל.א. לייקרס - פורטלנד (מוקלט)</td></tr>
<tr class="tr-header"><th><img src="y.svg" alt="ספורט מובייל" /></th></tr>
<tr><td class="date"><div>05:00</div></td><td></td><td class="text">NBA: לוס אנג׳לס לייקרס - פורטלנד</td></tr>
"""


class Sport5(unittest.TestCase):
    def test_found(self):
        self.assertEqual(channel.sport5_channel(game(), SPORT5), "ספורט 5")

    def test_only_app(self):
        page = SPORT5[SPORT5.index('<tr class="tr-header"><th><img src="y.svg"'):]
        self.assertEqual(channel.sport5_channel(game(), page), "אפליקציית ספורט 5")

    def test_time_mismatch(self):
        self.assertIsNone(channel.sport5_channel(game(tip="2026-10-28T09:00:00+00:00"), SPORT5))

    def test_publish_keeps_draft_channel(self):
        """‏ספורט 5 לא עונה (או לא מוצא) בשעת הפרסום: נשאר הערוץ מהטיוטה."""
        with mock.patch.object(channel, "sport5_channel", side_effect=OSError("timeout")):
            self.assertEqual(channel.tv_for(game(), {"tv_auto": "ספורט 5"}), "ספורט 5")
        with mock.patch.object(channel, "sport5_channel", return_value=None):
            self.assertEqual(channel.tv_for(game(), {"tv_auto": "ספורט 5"}), "ספורט 5")
            self.assertEqual(channel.tv_for(game(), {"tv_auto": "ספורט 5", "tv": ""}), "")
            self.assertIsNone(channel.tv_for(game(), {}))

    def test_tv_change_after_preview(self):
        """‏19.11.26: ספורט 5 העבירו את המשחק ל-5 Stars, והלוח «קפץ» לרגע חזרה. ‏מתפרסם רק שינוי שהחזיק שעה, ופעם אחת."""
        g, t0 = game(), dt.datetime(2026, 10, 27, 20, 0, tzinfo=UTC)
        m = lambda n: t0 + dt.timedelta(minutes=n)
        posted, found = [], ["ספורט 5"]
        with mock.patch.object(channel, "post", posted.append), \
                mock.patch.object(channel, "sport5_channel", lambda g: found[0]):
            # ‏הקפיצה של הערב: 5 Stars → ספורט 5 לחצי שעה → 5 Stars. ‏שום עדכון.
            gs = {"tv_said": "ספורט 5 Stars"}
            for n in (0, 15, 30):
                channel.tv_phase(g, gs, m(n))
            found[0] = "ספורט 5 Stars"
            channel.tv_phase(g, gs, m(45))
            self.assertEqual(posted, [])
            self.assertNotIn("tv_new", gs)
            # ‏שינוי אמיתי: מתפרסם אחרי שעה של יציבות, ורק פעם אחת
            gs, found[0] = {"tv_said": "ספורט 5"}, "ספורט 5 Stars"
            for n in (0, 15, 30, 45):
                channel.tv_phase(g, gs, m(n))
            self.assertEqual(posted, [])
            channel.tv_phase(g, gs, m(60))
            self.assertEqual(len(posted), 1)
            self.assertIn("משודר בספורט 5 Stars", posted[0])
            found[0] = "ספורט 5"
            for n in range(75, 300, 15):
                channel.tv_phase(g, gs, m(n))
            self.assertEqual(len(posted), 1)
            # ‏קריאה אחרת באמצע מאפסת את השעה
            gs, found[0] = {"tv_said": "ספורט 5"}, "ספורט 5 Stars"
            channel.tv_phase(g, gs, m(0))
            found[0] = "ספורט 6"
            channel.tv_phase(g, gs, m(30))
            found[0] = "ספורט 5 Stars"
            channel.tv_phase(g, gs, m(45))
            channel.tv_phase(g, gs, m(90))
            self.assertEqual(len(posted), 1)
            # ‏בחירה ידנית, אחרי הפתיחה, הודעה ישנה בלי tv_said, ומשחק שנעלם מהלוח
            channel.tv_phase(g, {"tv_said": "ספורט 5", "tv": "ספורט 5"}, t0)
            channel.tv_phase(g, {"tv_said": "ספורט 5"}, g["tip"])
            gs = {}
            channel.tv_phase(g, gs, t0)
            self.assertEqual(gs["tv_said"], "ספורט 5 Stars")
            found[0] = None
            gs = {"tv_said": "ספורט 5"}
            channel.tv_phase(g, gs, t0)
            self.assertEqual(gs["tv_said"], "ספורט 5")
        self.assertEqual(len(posted), 1)


    def test_wait_note_instead_of_poll(self):
        """‏דני בספק בשעת הסקר: הודעה שנעדכן, עם הערכת זמן. ‏פעם אחת, ולא כשכבר הוחלט."""
        g = game(tip="2026-11-20T01:00:00+00:00")  # ‏3:00 בלילה
        now = dt.datetime(2026, 11, 19, 13, 0, tzinfo=UTC)
        text = channel.wait_note_text(g, "Questionable", now)
        self.assertIn("דני עדיין בספק למשחק הלילה (3:00)", text)
        self.assertIn("בין 1:30 ל-2:30", text)
        self.assertIn("בספק גדול", channel.wait_note_text(g, "Doubtful", now))
        posted = []
        with mock.patch.object(channel, "post", posted.append):
            gs = {"status": "Questionable"}
            channel.send_wait_note(g, gs, now)
        self.assertEqual(len(posted), 1)
        self.assertIn("wait_note", gs)


class Flow(unittest.TestCase):
    """‏process() מול זמנים ומצבים שונים. ‏tg נאסף לרשימה במקום לשלוח."""

    def setUp(self):
        self.sent = []
        self.tmp = tempfile.TemporaryDirectory()
        patches = [
            mock.patch.object(channel, "STATE_PATH", os.path.join(self.tmp.name, "s.json")),
            mock.patch.object(channel, "ADMIN", "111"),
            mock.patch.object(channel, "CHANNEL", "@chan"),
            mock.patch.object(channel, "tg", self.fake_tg),
            mock.patch.object(channel, "card_for", lambda g, s: b"jpg"),
            mock.patch.object(channel, "final_card", lambda *a: b"jpg"),
            mock.patch.object(channel, "find_videos", lambda g, d: self.videos),
            mock.patch.object(channel, "sport5_channel", lambda g: "ספורט 5"),
            mock.patch.object(tracker, "hold_until", lambda now: None),
            mock.patch.object(channel, "career_log", lambda: self.log),
        ]
        self.log = []
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.injury = ("Available", "")
        mock.patch.object(channel, "injury", lambda g, official_only=False: self.injury).start()
        self.addCleanup(mock.patch.stopall)
        self.data = None
        mock.patch.object(channel, "get_json", lambda url: self.data).start()
        self.state = {"offset": 0, "games": {}}
        self.g = game()
        self.videos = {"deni": None, "game": None}

    def tearDown(self):
        self.tmp.cleanup()

    def fake_tg(self, method, params, photo=None):
        self.sent.append((method, params.get("chat_id"),
                          params.get("caption") or params.get("text") or params.get("question") or ""))
        return {"message_id": 7} if method != "getUpdates" else []

    def at(self, minutes_from_tip):
        channel.process(self.g, None, self.state, self.g["tip"] + dt.timedelta(minutes=minutes_from_tip))

    def channel_msgs(self):
        """‏בלי הסקר - יש לו בדיקות משלו."""
        return [t for m, c, t in self.sent if c == "@chan" and m in ("sendMessage", "sendPhoto")]

    def polls(self):
        return [(m, t) for m, c, t in self.sent if c == "@chan" and m in ("sendPoll", "stopPoll")]

    def test_poll_after_preview_and_closed(self):
        self.at(-17 * 60)   # ‏הודעת המשחק ב-12:00
        self.at(-14 * 60)   # ‏15:00 - הסקר
        self.at(-13 * 60)
        self.assertEqual(self.polls(), [("sendPoll", "כמה נקודות דני יקלע הלילה? 🏀")])
        self.data = summary(state="post", name="STATUS_FINAL", completed=True, periods=4, deni=PLAYED)
        self.at(150)
        self.at(160)
        self.assertEqual(self.polls()[1:], [("stopPoll", "")])
        self.assertFalse(any("התשובה" in t for t in self.channel_msgs()))   # ‏בלי תגובה עם התשובה

    def test_no_poll_when_doubtful(self):
        """‏בספק: במקום הסקר - «נעדכן ברגע שתצא», פעם אחת. ‏שוחרר אחר כך: עדכון, ואז הסקר."""
        self.injury = ("Questionable", "Ankle")
        self.at(-17 * 60)
        self.at(-14 * 60)
        self.at(-13 * 60)
        self.assertEqual(self.polls(), [])
        self.assertEqual(sum("⏳" in t for t in self.channel_msgs()), 1)
        self.injury = ("Available", "")
        self.at(-60)                 # ‏עדכון «כשיר»
        self.at(-55)                 # ‏והסקר בבדיקה שאחריו
        self.assertEqual([m for m, _ in self.polls()], ["sendPoll"])

    def test_no_wait_note_close_to_tip_or_out(self):
        self.injury = ("Questionable", "Ankle")
        self.at(-17 * 60)
        self.state["games"][self.g["id"]]["status"] = "Out"
        self.at(-14 * 60)
        self.state["games"][self.g["id"]]["status"] = "Questionable"
        self.at(-40)                 # ‏פחות מ-45 דקות לפתיחה
        self.assertFalse(any("⏳" in t for t in self.channel_msgs()))

    def test_milestone_posted_once(self):
        self.log = [{"id": "9", "type": 2, "season": 2027, "MIN": 30, "PTS": 9, "REB": 14, "AST": 3, "STL": 0, "BLK": 0}]
        hot = dict(PLAYED, stats=["37", "41", "15-22", "4-8", "7-8", "11", "3", "1", "1", "0", "1", "10", "2", "+5"])
        self.data = summary(state="post", name="STATUS_FINAL", completed=True, periods=4, deni=hot)
        self.at(150)
        self.at(155)
        self.assertEqual([t for t in self.channel_msgs() if "🏆" in t or "💪" in t],
                         ["🏆 שיא קריירה לדני: 41 נקודות!\n💪 דאבל-דאבל לדני, הראשון שלו העונה"])

    def test_draft_then_publish_once(self):
        self.at(-20 * 60 + 5)        # ‏9:05 → טיוטה לאיתמר
        self.assertEqual([(m, c) for m, c, _ in self.sent], [("sendPhoto", "111")])
        self.at(-20 * 60 + 10)       # ‏אין טיוטה שנייה
        self.assertEqual(len(self.sent), 1)
        self.at(-17 * 60 + 5)        # ‏12:05 → פרסום
        self.assertEqual(len(self.channel_msgs()), 1)
        self.at(-17 * 60 + 10)
        self.assertEqual(len(self.channel_msgs()), 1)

    def test_no_draft_on_shabbat(self):
        with mock.patch.object(tracker, "hold_until", lambda now: now):
            self.at(-20 * 60 + 5)
        self.assertEqual(self.sent, [])
        self.at(-17 * 60 + 5)        # ‏הפרסום יוצא בכל זאת
        self.assertEqual(len(self.channel_msgs()), 1)

    def test_publish_now_button(self):
        self.at(-20 * 60 + 5)
        self.state["games"]["1"]["go"] = True
        self.at(-20 * 60 + 10)
        self.assertEqual(len(self.channel_msgs()), 1)

    def test_skip_button(self):
        self.at(-20 * 60 + 5)
        self.state["games"]["1"]["skip"] = True
        self.at(-17 * 60 + 5)
        self.assertEqual(self.channel_msgs(), [])

    def test_manual_tv_wins(self):
        self.state["games"]["1"] = {"tv": "5MAX"}
        self.at(-17 * 60 + 5)
        self.assertIn("ב-5MAX", self.channel_msgs()[0])

    def test_doubt_resolved_once(self):
        self.injury = ("Questionable", "Right Ankle")
        self.at(-17 * 60 + 5)
        self.assertIn("בספק", self.channel_msgs()[0])
        self.at(-120)
        self.at(-115)
        msgs = self.channel_msgs()   # ‏אין שינוי - רק «נעדכן ברגע שתצא» במקום הסקר
        self.assertEqual(len(msgs), 2)
        self.assertIn("⏳", msgs[1])
        self.injury = ("Available", "")
        self.at(-60)
        self.at(-55)
        self.assertEqual(self.channel_msgs()[2:], ["✅ עדכון: דני כשיר וישחק הלילה!"])

    def test_newly_doubtful_after_preview(self):
        self.at(-17 * 60 + 5)
        self.injury = ("Out", "Illness")
        self.at(-60)
        self.assertEqual(self.channel_msgs()[1], "❌ עדכון: דני לא ישחק הלילה (מחלה)")

    def test_questionable_then_on_court(self):
        self.injury = ("Questionable", "")
        self.at(-17 * 60 + 5)
        self.data = summary(deni=PLAYED)
        self.at(12)
        self.at(17)
        self.assertEqual(self.channel_msgs()[1:], ["✅ דני על המגרש!"])

    def test_half_only_if_played(self):
        self.state["games"]["1"] = {"preview": "x", "status": "Available"}
        self.data = summary(name="STATUS_HALFTIME", deni=PLAYED)
        self.at(70)
        self.at(75)
        self.assertEqual(len(self.channel_msgs()), 1)
        self.assertTrue(self.channel_msgs()[0].startswith("מחצית"))

    def test_no_half_if_not_played(self):
        self.state["games"]["1"] = {"preview": "x"}
        self.data = summary(name="STATUS_HALFTIME", deni=DNP)
        self.at(70)
        self.assertEqual(self.channel_msgs(), [])

    def test_final_once(self):
        self.state["games"]["1"] = {"preview": "x", "half": True}
        self.data = summary(state="post", name="STATUS_FINAL", completed=True, periods=4, deni=PLAYED)
        self.at(150)
        self.at(155)
        self.assertEqual(len(self.channel_msgs()), 1)
        self.assertTrue(self.channel_msgs()[0].startswith("פורטלנד מפסידה ללייקרס"))

    def final_then(self, played=True):
        self.state["games"]["1"] = {"preview": "x", "half": True}
        self.data = summary(state="post", name="STATUS_FINAL", completed=True, periods=4,
                            deni=PLAYED if played else DNP)
        self.at(150)   # ‏הסיום

    def test_highlights_deni_first(self):
        self.final_then()
        self.videos = {"deni": "https://youtu.be/d", "game": "https://youtu.be/g"}
        self.at(160)
        self.at(240)
        self.assertEqual(self.channel_msgs()[1:], ["🎥 ההיילייטס של דני מהמשחק\nhttps://youtu.be/d"])

    def test_highlights_waits_then_game(self):
        self.final_then()
        self.videos = {"deni": None, "game": "https://youtu.be/g"}
        self.at(160)                              # ‏10 דקות אחרי הסיום: מחכים לסרטון של דני
        self.assertEqual(len(self.channel_msgs()), 1)
        self.at(215)                              # ‏שעה וחמש: התקציר
        self.at(220)
        self.assertEqual(self.channel_msgs()[1:], ["🎥 תקציר המשחק\nhttps://youtu.be/g"])
        self.videos = {"deni": "https://youtu.be/d", "game": "https://youtu.be/g"}
        self.at(230)                              # ‏סרטון של דני שהגיע מאוחר - עדיין יוצא
        self.assertEqual(self.channel_msgs()[-1], "🎥 ההיילייטס של דני מהמשחק\nhttps://youtu.be/d")

    def test_highlights_no_wait_if_not_played(self):
        self.final_then(played=False)
        self.videos = {"deni": "https://youtu.be/d", "game": "https://youtu.be/g"}
        self.at(155)
        self.assertEqual(self.channel_msgs()[1:], ["🎥 תקציר המשחק\nhttps://youtu.be/g"])

    def test_highlights_stop_after_4h(self):
        self.final_then()
        self.videos = {"deni": "https://youtu.be/d", "game": None}
        self.at(150 + 4 * 60 + 5)
        self.assertEqual(len(self.channel_msgs()), 1)

    def test_postponed(self):
        self.state["games"]["1"] = {"preview": "x"}
        self.data = summary(state="post", name="STATUS_POSTPONED")
        self.at(30)
        self.at(35)
        self.assertEqual(self.channel_msgs(), ["📅 המשחק של פורטלנד נגד הלייקרס נדחה"])


def log_game(gid, pts=10, reb=5, ast=3, stl=0, blk=0, type_=2, season=2027, mins=30):
    return {"id": gid, "type": type_, "season": season, "MIN": mins, "PTS": pts, "REB": reb,
            "AST": ast, "STL": stl, "BLK": blk}


class Milestones(unittest.TestCase):
    def row(self, pts, reb, ast, stl=0, blk=0):
        return {"PTS": str(pts), "REB": str(reb), "AST": str(ast), "STL": str(stl), "BLK": str(blk)}

    def test_nothing_special(self):
        log = [log_game(str(i), pts=25) for i in range(10)]
        self.assertEqual(channel.milestones(game(), self.row(18, 6, 4), log), [])

    def test_career_high_and_tie(self):
        log = [log_game("1", pts=30, reb=12, ast=9)]
        self.assertEqual(channel.milestones(game(), self.row(31, 12, 2), log),
                         ["🏆 שיא קריירה לדני: 31 נקודות!", "🏆 דני השווה את שיא הקריירה שלו: 12 ריבאונדים",
                          "💪 דאבל-דאבל לדני, ה-2 שלו העונה"])   # ‏גם המשחק ב-log היה דאבל-דאבל

    def test_no_career_high_on_small_numbers(self):
        self.assertEqual(channel.milestones(game(), self.row(12, 4, 3), []), [])

    def test_double_double_count_this_season_only(self):
        log = [log_game("1", pts=20, reb=10, season=2026), log_game("2", pts=20, reb=10), log_game("3", pts=12, ast=10),
               log_game("4", pts=20, reb=10, type_=3)]
        self.assertEqual(channel.milestones(game(), self.row(15, 11, 2), log + [log_game("5", pts=40, reb=20, ast=12)]),
                         ["💪 דאבל-דאבל לדני, ה-3 שלו העונה"])

    def test_triple_double(self):
        log = [log_game("1", pts=30, reb=15, ast=12), log_game("2", pts=12, reb=10, ast=10)]
        self.assertEqual(channel.milestones(game(), self.row(14, 10, 10), log), ["🔥 טריפל-דאבל לדני! ה-3 בקריירה"])

    def test_career_totals_regular_season_only(self):
        log = [log_game(str(i), pts=25, reb=0, ast=0) for i in range(197)] + [   # ‏199 משחקים, 4,975 נקודות
            log_game("x", pts=40, reb=0, ast=0), log_game("y", pts=10, reb=0, ast=0),
            log_game("p", pts=25, reb=0, ast=0, type_=3)]
        self.assertEqual(channel.milestones(game(), self.row(30, 0, 0), log),   # ‏4,975 → 5,005
                         ["🎉 דני עבר את רף 5,000 הנקודות בקריירה ב-NBA!", "🎂 המשחק ה-200 של דני בעונה הסדירה של ה-NBA"])
        self.assertEqual(channel.milestones(game(type_=3), self.row(30, 0, 0), log), [])

    def test_career_log_season_types(self):
        def season(y):
            ev = lambda gid, pts: {"eventId": gid, "stats": ["30", str(pts)]}
            return {"labels": ["MIN", "PTS"], "seasonTypes": [
                {"displayName": f"{y} Play In Regular Season", "categories": [{"type": "event", "events": [ev(f"{y}i", 9)]}]},
                {"displayName": f"{y} Regular Season", "categories": [{"type": "event", "events": [ev(f"{y}r", 20), ev(f"{y}a", 8)]},
                                                                     {"type": "total", "events": []}]},
                {"displayName": f"{y} Postseason", "categories": [{"type": "event", "events": [ev(f"{y}p", 30)]}]},
                {"displayName": f"{y} Preseason", "categories": [{"type": "event", "events": [ev(f"{y}x", 5)]}]}],
                "events": {f"{y}{k}": {"team": {"id": "111386" if k == "a" else "22"}} for k in "irpxa"},
                "filters": [{"name": "season", "options": [{"value": "2027"}, {"value": "2026"}]}]}
        with mock.patch.object(channel, "get_json", lambda url: season(url[-4:] if "season=" in url else "2027")):
            log = channel.career_log()
        self.assertEqual([(g["id"], g["type"], g["season"], g["PTS"]) for g in log],
                         [("2027i", 5, 2027, 9), ("2027r", 2, 2027, 20), ("2027p", 3, 2027, 30),
                          ("2026i", 5, 2026, 9), ("2026r", 2, 2026, 20), ("2026p", 3, 2026, 30)])

    def test_waits_for_gamelog(self):
        prev = game(gid="8")
        with mock.patch.object(channel, "get_json", lambda url: summary(deni=PLAYED)):
            self.assertFalse(channel.log_has_previous([log_game("1")], prev))
        with mock.patch.object(channel, "get_json", lambda url: summary(deni=DNP)):
            self.assertTrue(channel.log_has_previous([log_game("1")], prev))
        self.assertTrue(channel.log_has_previous([log_game("8")], prev))


class Shots(unittest.TestCase):
    def play(self, x, y, made, who=tracker.PLAYER_ID, kind="Jump Shot", period=1, clock="5:00"):
        return {"shootingPlay": True, "scoringPlay": made, "participants": [{"athlete": {"id": who}}],
                "type": {"text": kind}, "coordinate": {"x": x, "y": y},
                "period": {"number": period}, "clock": {"displayValue": clock}}

    def test_parse(self):
        data = {"plays": [self.play(25, 1, True), self.play(3, 2, False), self.play(10, 10, True, who="1"),
                          self.play(-214748340, -214748365, True, kind="Free Throw - 1 of 2"),
                          {"shootingPlay": False, "participants": [{"athlete": {"id": tracker.PLAYER_ID}}]}]}
        self.assertEqual(channel.deni_shots(data), [(25, 1, True), (3, 2, False)])

    def test_heaves(self):
        # ‏החטאה מחצי מגרש בסוף רבע 1-3 לא נספרת. ‏קליעה כזו, או החטאה ברבע הרביעי, כן.
        data = {"plays": [self.play(25, 60, False, period=2, clock="0.0"), self.play(25, 60, True, period=2, clock="0.4"),
                          self.play(25, 60, False, period=4, clock="0.0"), self.play(25, 60, False, period=1, clock="8.0")]}
        self.assertEqual(channel.deni_shots(data), [(25, 60, True), (25, 60, False), (25, 60, False)])
        self.assertEqual(channel.deni_shots({"plays": [self.play(25, 200, False)]}), [None])

    def test_waits_until_counts_match(self):
        sent = []
        gs = {"final_at": "2026-10-28T05:30:00+00:00"}
        data = {"plays": [self.play(25, 1, True)]}
        row = {"FG": "1-2", "3PT": "0-0"}
        with mock.patch.object(channel, "tg", lambda *a: sent.append(a)):
            channel.shots_phase(game(), gs, dt.datetime(2026, 10, 28, 6, 0, tzinfo=UTC), data, row)
            self.assertEqual((sent, gs.get("shots")), ([], None))
            channel.shots_phase(game(), gs, dt.datetime(2026, 10, 28, 7, 0, tzinfo=UTC), data, row)
            self.assertEqual((sent, gs.get("shots")), ([], True))   # ‏אחרי שעה מוותרים


class Weekly(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in [mock.patch.object(channel, "STATE_PATH", os.path.join(self.tmp.name, "s.json")),
                  mock.patch.object(channel, "ADMIN", "111"), mock.patch.object(channel, "CHANNEL", "@chan"),
                  mock.patch.object(channel, "tg", self.fake_tg),
                  mock.patch.object(channel, "week_post", lambda gl: (channel.week_text([(g, None) for g in gl]), b"jpg")),
                  mock.patch.object(tracker, "hold_until", lambda now: None)]:
            p.start()
            self.addCleanup(p.stop)
        # ‏שבוע של 1.11 (ראשון): משחק בלילה שבין ראשון לשני, משחק ערב בשבת, ומשחק בלילה שבין שבת
        # ‏לראשון (שייך לשבת, ולכן לשבוע הזה). ‏ראשון בערב 8.11 - לשבוע הבא.
        self.games = [game("2026-11-02T03:00:00+00:00", gid="a", abbr="DEN"),
                      game("2026-11-07T18:00:00+00:00", gid="b", abbr="UTAH", home=True),
                      game("2026-11-08T03:00:00+00:00", gid="c"),
                      game("2026-11-08T18:00:00+00:00", gid="d")]
        self.state = {"offset": 0, "games": {}}

    def fake_tg(self, method, params, photo=None):
        self.sent.append((method, params.get("chat_id"), params.get("caption") or params.get("text") or ""))
        return {"message_id": 5}

    def at(self, hhmm, day=1):
        h, m = map(int, hhmm.split(":"))
        channel.weekly_phase(self.state, self.games, dt.datetime(2026, 11, day, h, m, tzinfo=channel.IL))

    def test_week_text(self):
        self.assertEqual(channel.week_text([(self.games[0], "ספורט 5"), (self.games[1], None)]),
                         "משחקי השבוע:\n\n🔸 בין ראשון לשני (5:00) נגד דנבר (בחוץ) · ספורט 5\n"
                         "🔸 בשבת (20:00) נגד יוטה (בבית)")
        self.assertEqual([g["id"] for g in channel.week_games(self.games, dt.date(2026, 11, 1))], ["a", "b", "c"])

    def test_draft_then_publish_once(self):
        self.at("7:50")
        self.at("8:00")
        self.at("10:55")
        self.assertEqual([(m, c) for m, c, t in self.sent], [("sendPhoto", "111")])
        self.at("11:00")
        self.at("11:05")
        self.at("12:00", day=2)
        self.assertEqual([c for m, c, t in self.sent if m == "sendPhoto"], ["111", "@chan"])

    def test_publish_now_and_skip(self):
        self.at("8:00")
        channel.weekly_answer(self.state, "go")
        self.at("8:05")
        self.assertEqual([c for m, c, t in self.sent if m == "sendPhoto"], ["111", "@chan"])
        self.state, self.sent = {"offset": 0, "games": {}}, []
        self.at("8:00")
        channel.weekly_answer(self.state, "skip")
        self.at("11:00")
        self.assertEqual([c for m, c, t in self.sent if m == "sendPhoto"], ["111"])

    def test_no_draft_on_holiday_still_publishes(self):
        with mock.patch.object(tracker, "hold_until", lambda now: now):
            self.at("8:00")
            self.at("11:00")
        self.assertEqual([c for m, c, t in self.sent if m == "sendPhoto"], ["@chan"])

    def test_no_games_no_post(self):
        self.games = []
        self.at("11:00")
        self.assertEqual(self.sent, [])


class Interviews(unittest.TestCase):
    def test_posts_once_only_deni(self):
        now = dt.datetime(2026, 10, 28, 7, 0, tzinfo=UTC)
        feed = [("Deni Avdija Postgame Interview | Trail Blazers 110, Kings 100", "https://yt/1", now - dt.timedelta(hours=1)),
                ("Deni Avdija Media Availability", "https://yt/2", now - dt.timedelta(hours=5)),
                ("Deni Avdija Highlights (30 PTS)", "https://yt/3", now - dt.timedelta(hours=1)),
                ("Micah Nori Postgame Interview", "https://yt/4", now - dt.timedelta(hours=1)),
                ("Deni Avdija Media Availability", "https://yt/5", now - dt.timedelta(days=2))]
        posted, state = [], {}
        with mock.patch.object(channel, "youtube", lambda cid: feed), \
                mock.patch.object(channel, "post", posted.append), mock.patch.object(channel, "save_state", lambda s: None):
            channel.interviews_phase(state, now, "POR")
            channel.interviews_phase(state, now + dt.timedelta(minutes=30), "POR")
            channel.interviews_phase(state, now + dt.timedelta(minutes=10), "POR")   # ‏לא בדקה של בדיקה
        self.assertEqual(posted, ["🎙️ דני מדבר עם התקשורת\nhttps://yt/2", "🎙️ דני אחרי המשחק\nhttps://yt/1"])


class Videos(unittest.TestCase):
    def test_find(self):
        tip = dt.datetime(2026, 10, 24, 2, 0, tzinfo=UTC)
        g = game(tip=tip.isoformat(), abbr="SAC")
        data = summary()
        data["header"]["competitions"][0]["competitors"][1]["team"].update(name="Kings", location="Sacramento")
        data["videos"] = [{"headline": "Deni Avdija drains the three", "links": {"web": {"href": "https://espn/d"}}},
                          {"headline": "Portland vs. Sacramento: Game Highlights", "links": {"web": {"href": "https://espn/g"}}}]
        late = tip + dt.timedelta(hours=3)
        feeds = {
            channel.TEAM_YOUTUBE["POR"]: [
                ("Micah Nori Postgame Interview | Trail Blazers 110, Kings 100", "https://yt/i", late),
                ("Game Highlights: Portland Trail Blazers 110, Sacramento Kings 100", "https://yt/g", late),
                ("Game Highlights: Portland Trail Blazers 99, Phoenix Suns 98", "https://yt/old", tip - dt.timedelta(days=2)),
            ],
            channel.NBA_YOUTUBE: [("Deni Avdija Highlights | Blazers vs Kings", "https://yt/d", late),
                                  ("Deni Avdija Postgame Interview", "https://yt/x", late)],
        }
        with mock.patch.object(channel, "youtube", lambda cid: feeds[cid]):
            self.assertEqual(channel.find_videos(g, data), {"deni": "https://yt/d", "game": "https://yt/g"})
        with mock.patch.object(channel, "youtube", lambda cid: []):   # ‏אין יוטיוב: לא נופלים ל-ESPN
            self.assertEqual(channel.find_videos(g, data), {"deni": None, "game": None})


    def test_youtube_page(self):
        # ‏הגיבוי כשה-RSS של יוטיוב נופל: דף הסרטונים של הערוץ, עם «לפני X» במקום זמן.
        def item(vid, title, ago):
            return {"richItemRenderer": {"content": {"lockupViewModel": {"contentId": vid, "metadata": {
                "lockupMetadataViewModel": {"title": {"content": title}, "metadata": {"contentMetadataViewModel": {
                    "metadataRows": [{"metadataParts": [{"text": {"content": "12K views"}},
                                                        {"text": {"content": ago}}]}]}}}}}}}}
        data = {"contents": [item("aaaaaaaaaaa", "Game Highlights: Portland Trail Blazers 110, Kings 100", "2 hours ago"),
                             item("bbbbbbbbbbb", "Old", "1d ago"), item("ccccccccccc", "Live", "Streaming now"),
                             item("ddddddddddd", "Older", "2mo ago")]}
        page = f"<script>var ytInitialData = {json.dumps(data)};</script>"
        now = dt.datetime(2026, 10, 29, 12, 0, tzinfo=UTC)
        self.assertEqual(channel.youtube_page(page, now), [
            ("Game Highlights: Portland Trail Blazers 110, Kings 100", "https://www.youtube.com/watch?v=aaaaaaaaaaa",
             dt.datetime(2026, 10, 29, 10, 0, tzinfo=UTC)),
            ("Old", "https://www.youtube.com/watch?v=bbbbbbbbbbb", dt.datetime(2026, 10, 28, 12, 0, tzinfo=UTC)),
            ("Older", "https://www.youtube.com/watch?v=ddddddddddd", dt.datetime(2026, 8, 30, 12, 0, tzinfo=UTC)),
        ])


class Updates(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.updates = []
        self.tmp = tempfile.TemporaryDirectory()
        for p in [mock.patch.object(channel, "STATE_PATH", os.path.join(self.tmp.name, "s.json")),
                  mock.patch.object(channel, "ADMIN", "111"),
                  mock.patch.object(channel, "tg", self.fake_tg)]:
            p.start()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(self.tmp.cleanup)
        self.g = game()
        self.state = {"offset": 0, "games": {"1": {"draft": 7, "draft_status": ["Available", ""], "tv_auto": "ספורט 5"}}}

    def fake_tg(self, method, params, photo=None):
        if method == "getUpdates":
            return self.updates
        self.sent.append((method, params))
        return {}

    def test_button_changes_tv_and_refreshes(self):
        self.updates = [{"update_id": 5, "callback_query": {"id": "q", "from": {"id": 111}, "data": "1|tv|s5p"}}]
        channel.handle_updates(self.state, [self.g])
        self.assertEqual(self.state["games"]["1"]["tv"], "ספורט 5+")
        self.assertEqual(self.state["offset"], 6)
        self.assertIn("editMessageCaption", [m for m, _ in self.sent])

    def test_old_webhook_removed(self):
        calls = []

        def tg(method, params, photo=None):
            calls.append(method)
            if method == "getUpdates" and "deleteWebhook" not in calls:
                raise RuntimeError("Telegram getUpdates: Conflict: can't use getUpdates method while webhook is active")
            return []
        with mock.patch.object(channel, "tg", tg):
            channel.handle_updates(self.state, [self.g])
        self.assertEqual(calls, ["getUpdates", "deleteWebhook", "getUpdates"])

    def test_stranger_ignored(self):
        self.updates = [{"update_id": 5, "callback_query": {"id": "q", "from": {"id": 999}, "data": "1|go"}},
                        {"update_id": 6, "message": {"chat": {"type": "private", "id": 999}, "from": {"id": 999}, "text": "שלום"}}]
        channel.handle_updates(self.state, [self.g])
        self.assertNotIn("go", self.state["games"]["1"])
        self.assertNotIn("headline", self.state["games"]["1"])

    def test_headline_and_reset(self):
        msg = lambda t, i: {"update_id": i, "message": {"chat": {"type": "private", "id": 111}, "from": {"id": 111}, "text": t}}
        self.updates = [msg("הלילה המשחק החשוב בקריירה!", 1)]
        channel.handle_updates(self.state, [self.g])
        self.assertEqual(self.state["games"]["1"]["headline"], "הלילה המשחק החשוב בקריירה!")
        self.updates = [msg("/reset", 2)]
        channel.handle_updates(self.state, [self.g])
        self.assertEqual(self.state["games"]["1"]["headline"], "")


class Announce(unittest.TestCase):
    def test_text(self):
        g1 = game(tip="2026-10-22T02:00:00+00:00", home=True, abbr="PHX", gid="1")
        g2 = game(tip="2026-10-24T02:00:00+00:00", abbr="SAC", gid="2")
        past = [(g1, summary(completed=True, ours=110, theirs=100, periods=4, deni=PLAYED)),
                (g2, summary(completed=True, ours=99, theirs=101, periods=5, deni=DNP))]
        text = channel.announce_text(past, game())
        self.assertTrue(text.startswith("חוזרים לעדכן!"))
        self.assertIn("🔸 פתיחת העונה, בבית מול פיניקס: ניצחון 110-100\n"
                      "דני: 12 נקודות, 4 ריבאונדים, 3 אסיסטים ב-17 דקות", text)
        self.assertIn("🔸 24.10, בחוץ מול סקרמנטו: הפסד 101-99 אחרי הארכה\nדני לא שיחק", text)
        self.assertTrue(text.endswith("משחק הבא בין שלישי לרביעי (5:00) נגד הלייקרס (בחוץ)"))
        self.assertLess(len(text), 1024)

    def test_season_label(self):
        self.assertEqual(channel.season_label(dt.datetime(2026, 10, 26)), "עונת 2026/27")
        self.assertEqual(channel.season_label(dt.datetime(2027, 3, 1)), "עונת 2026/27")

    def test_publish_only_after_go(self):
        sent = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(channel, "tg", lambda m, p, photo=None: sent.append((m, p.get("chat_id"))) or {}), \
                mock.patch.object(channel, "STATE_PATH", os.path.join(tmp.name, "s.json")), \
                mock.patch.object(channel, "CHANNEL", "@chan"), mock.patch.object(channel, "ADMIN", "111"):
            state = {"announce": {"draft": 3, "photo": "F", "caption": "c"}}
            channel.announce_answer(state, "no")
            self.assertNotIn(("sendPhoto", "@chan"), sent)
            state = {"announce": {"draft": 3, "photo": "F", "caption": "c"}}
            channel.announce_answer(state, "go")
            channel.announce_answer(state, "go")   # ‏לחיצה כפולה - פרסום אחד
            self.assertEqual(sent.count(("sendPhoto", "@chan")), 1)


class Article(unittest.TestCase):
    DRAFT = "📝 טיוטה · כתבה לפני המשחק\n\nכותרת <הכתבה>\nפסקה ראשונה\n\nפסקה שנייה"

    def setUp(self):
        self.sent = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in [mock.patch.object(channel, "STATE_PATH", os.path.join(tmp.name, "s.json")),
                  mock.patch.object(channel, "ADMIN", "111"), mock.patch.object(channel, "CHANNEL", "@chan"),
                  mock.patch.object(channel, "tg", lambda m, p, photo=None: self.sent.append((m, p)) or {})]:
            p.start()
        self.addCleanup(mock.patch.stopall)
        self.state = {"offset": 0, "games": {}}

    def in_channel(self):
        return [p["text"] for _, p in self.sent if p.get("chat_id") == "@chan"]

    def test_text_drops_draft_line_and_escapes(self):
        self.assertEqual(channel.art_text(self.DRAFT), "<b>כותרת &lt;הכתבה&gt;</b>\nפסקה ראשונה\n\nפסקה שנייה")

    def test_published_only_after_go_and_once(self):
        msg = {"message_id": 9, "text": self.DRAFT}
        channel.art_answer(self.state, "go", msg)
        channel.art_answer(self.state, "go", msg)
        self.assertEqual(len(self.in_channel()), 1)
        self.assertNotIn("טיוטה", self.in_channel()[0])

    def test_reject_publishes_nothing(self):
        channel.art_answer(self.state, "no", {"message_id": 9, "text": self.DRAFT})
        self.assertEqual(self.in_channel(), [])
        channel.art_answer(self.state, "go", {"message_id": 9, "text": self.DRAFT})
        self.assertEqual(self.in_channel(), [])

    def test_unreadable_draft_stays_open(self):
        channel.art_answer(self.state, "go", {"message_id": 9})
        self.assertEqual(self.in_channel(), [])
        channel.art_answer(self.state, "go", {"message_id": 9, "text": self.DRAFT})
        self.assertEqual(len(self.in_channel()), 1)

    def test_stranger_button_ignored(self):
        with mock.patch.object(channel, "tg", lambda m, p, photo=None: [
                {"update_id": 1, "callback_query": {"id": "q", "from": {"id": 999}, "data": "art|go",
                                                    "message": {"message_id": 9, "text": self.DRAFT}}}]
                if m == "getUpdates" else self.sent.append((m, p)) or {}):
            channel.handle_updates(self.state, [])
        self.assertEqual(self.in_channel(), [])


class BackToBack(unittest.TestCase):
    """‏11.11.26: שני משחקים רצופים מול אוקלהומה, הראשון ב-6:00. ‏ההודעות לא התייחסו לזה."""

    def pair(self, home2=True, abbr2="OKC"):
        first = game(tip="2026-11-11T04:00:00+00:00", home=True, abbr="OKC", gid="1")  # ‏רביעי 6:00
        second = game(tip="2026-11-12T03:00:00+00:00", home=home2, abbr=abbr2, gid="2")  # ‏חמישי 5:00
        second["prev"] = first
        return first, second

    def test_morning_game(self):
        first, _ = self.pair()
        self.assertEqual(channel.when_word(first["tip"], channel.preview_at(first["tip"])), "מחר בבוקר")
        self.assertEqual(channel.when_word(first["tip"], first["tip"] - dt.timedelta(hours=1)), "הבוקר")
        self.assertEqual(channel.opening(first), "פורטלנד ודני מארחים מחר בבוקר (6:00) את אוקלהומה סיטי🏀")
        self.assertEqual(channel.day_phrase(first["tip"]), "ביום רביעי בבוקר")

    def test_night_reference(self):
        tip = dt.datetime(2026, 11, 12, 3, 0, tzinfo=UTC)  # ‏חמישי 5:00
        il = lambda h, d=11: dt.datetime(2026, 11, d, h, 0, tzinfo=channel.IL)
        self.assertEqual(channel.when_word(tip, il(9)), "הלילה")
        self.assertEqual(channel.when_word(tip, il(3, 12)), "הלילה")
        self.assertEqual(channel.when_word(tip, il(23, 10)), "מחר בלילה")
        self.assertEqual(channel.when_word(dt.datetime(2026, 10, 31, 20, 30, tzinfo=UTC),
                                           dt.datetime(2026, 10, 31, 12, 0, tzinfo=channel.IL)), "הערב")  # ‏22:30

    def test_opening_same_rival(self):
        _, second = self.pair()
        self.assertEqual(channel.opening(second),
                         "פורטלנד ודני מארחים שוב הלילה (5:00) את אוקלהומה סיטי, יום אחרי המשחק הקודם ביניהן🏀")

    def test_opening_other_rival(self):
        _, second = self.pair(home2=False, abbr2="MIN")
        self.assertEqual(channel.opening(second),
                         "פורטלנד ודני מתארחים הלילה (5:00) אצל מינסוטה, יום אחרי המשחק מול אוקלהומה סיטי🏀")

    def test_opening_no_b2b(self):
        g = game()
        g["prev"] = game(tip="2026-10-24T03:00:00+00:00", abbr="SAC")
        self.assertEqual(channel.opening(g), "פורטלנד ודני מתארחים הלילה (5:00) אצל הלייקרס🏀")

    def test_final_next_tonight(self):
        first, second = self.pair()
        with mock.patch.object(channel, "now_utc", return_value=first["tip"] + dt.timedelta(hours=2, minutes=30)):
            text = channel.final_text(first, 100, 108, 0, channel.deni_box(summary(deni=PLAYED)), second)
        self.assertTrue(text.endswith("משחק הבא כבר הלילה (5:00), שוב נגד אוקלהומה סיטי (בבית)"), text)

    def test_pair_lines(self):
        _, second = self.pair()
        row = channel.deni_box(summary(deni=PLAYED))
        line = lambda ours, theirs, prev_won: channel.final_text(second, ours, theirs, 0, row, None, prev_won).split("\n")[1]
        self.assertEqual(line(110, 100, False), "יום אחרי ההפסד, פורטלנד מחזירה לאוקלהומה סיטי")
        self.assertEqual(line(100, 110, True), "יום אחרי הניצחון, אוקלהומה סיטי מחזירה לפורטלנד")
        self.assertEqual(line(110, 100, True), "ניצחון שני ברצף על אוקלהומה סיטי")
        self.assertEqual(line(100, 110, False), "הפסד שני ברצף לאוקלהומה סיטי")
        self.assertEqual(line(110, 100, None), "דני מסיים את המשחק עם")  # ‏בלי המשחק הקודם: בלי השורה

    def test_schedule_links_prev(self):
        events = [{"id": i, "date": d, "competitions": [{"competitors": [
            {"homeAway": "home", "team": {"id": "22", "abbreviation": "POR"}},
            {"homeAway": "away", "team": {"id": "25", "abbreviation": "OKC"}}]}]}
            for i, d in (("2", "2026-11-12T03:00Z"), ("1", "2026-11-11T04:00Z"))]
        with mock.patch.object(channel, "get_json", side_effect=[{"events": events}, {}, {}]):
            games = channel.schedule("22")
        self.assertNotIn("prev", games[0])
        self.assertEqual(games[1]["prev"]["id"], "1")

    def test_week_again(self):
        _, second = self.pair()
        self.assertIn("שוב נגד אוקלהומה סיטי", channel.week_text([(second, None)]))


if __name__ == "__main__":
    unittest.main()


class MidGameInjury(unittest.TestCase):
    """‏1.12.26: דני ירד באמצע המשחק מול ניו אורלינס ולא חזר, והערוץ לא אמר כלום."""
    TIP = "2026-10-28T03:00:00+00:00"

    def item(self, minutes, headline):
        t = tracker.parse_time(self.TIP) + dt.timedelta(minutes=minutes)
        return {"published": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "headline": headline}

    def feed(self):
        return [
            self.item(116, "Avdija will not return to Sunday's game against the Pelicans due to a right quad contusion."),
            self.item(104, "Avdija left Sunday's game against the Pelicans for the locker room due to an apparent right leg injury, Casey Holdahl reports."),
            self.item(-300, "Avdija (quad) was left off the injury report and will play Sunday."),
        ]

    def at(self, minutes):
        return tracker.parse_time(self.TIP) + dt.timedelta(minutes=minutes)

    def test_kinds(self):
        self.assertEqual(channel.injury_kind("Avdija won't return Sunday due to a sprained ankle."), "out")
        self.assertEqual(channel.injury_kind("Avdija is questionable to return to Sunday's game with a hip injury."), "left")
        self.assertEqual(channel.injury_kind("Avdija has returned to Sunday's game."), "back")
        self.assertIsNone(channel.injury_kind("Avdija (quad) was left off the injury report."))
        self.assertIsNone(channel.injury_kind("Avdija will play Sunday."))

    def test_part(self):
        self.assertEqual(channel.injury_part("left the game due to an apparent right leg injury, X reports."), "רגל ימין")
        self.assertEqual(channel.injury_part("won't return due to a right quad contusion."), "ירך ימין")
        self.assertEqual(channel.injury_part("Avdija (ankle) won't return Sunday."), "קרסול")
        self.assertEqual(channel.injury_part("Avdija exited Sunday's game."), "")

    def test_sequence_posts_once_each(self):
        gs, posts = {}, []
        with mock.patch.object(channel, "post", posts.append):
            for m in (100, 106, 110, 120, 130):
                channel.injury_phase(game(self.TIP), gs, self.at(m), self.feed())
        self.assertEqual(posts, ["⚠️ דני ירד לחדר ההלבשה, כנראה עם פציעה ברגל ימין. נעדכן כאן",
                                 "❌ דני לא יחזור למשחק בגלל הפציעה בירך ימין"])
        self.assertEqual(channel.injury_final_line(gs), "דני יצא באמצע המשחק בגלל הפציעה בירך ימין ולא חזר")

    def test_both_at_once_posts_only_latest(self):
        gs, posts = {}, []
        with mock.patch.object(channel, "post", posts.append):
            channel.injury_phase(game(self.TIP), gs, self.at(125), self.feed())
        self.assertEqual(posts, ["❌ דני לא יחזור למשחק בגלל הפציעה בירך ימין"])

    def test_returned(self):
        feed = [self.item(60, "Avdija left Sunday's game with a left ankle injury."),
                self.item(75, "Avdija has returned to Sunday's game.")]
        gs, posts = {}, []
        with mock.patch.object(channel, "post", posts.append):
            channel.injury_phase(game(self.TIP), gs, self.at(65), feed)
            channel.injury_phase(game(self.TIP), gs, self.at(80), feed)
        self.assertEqual(posts[-1], "✅ דני חזר למשחק")
        self.assertEqual(channel.injury_final_line(gs), "")

    def test_quiet_at_final(self):
        gs, posts = {"inj": "left", "inj_part": "רגל ימין"}, []
        with mock.patch.object(channel, "post", posts.append):
            channel.injury_phase(game(self.TIP), gs, self.at(150), self.feed(), True)
        self.assertEqual(posts, [])
        self.assertEqual(gs["inj"], "out")

    def test_final_text_line(self):
        text = channel.final_text(game(), 112, 108, 0, channel.deni_box(summary(deni=PLAYED)), None,
                                  injured="דני יצא באמצע המשחק בגלל הפציעה בירך ימין ולא חזר")
        self.assertIn("ולא חזר", text.splitlines()[-1])


class Cup(unittest.TestCase):
    """‏גביע ה-NBA (4.12.26): ESPN מסמנים ב-notes, וה-type נשאר עונה סדירה."""

    def cup(self, stage, **kw):
        return {**game(**kw), "cup": stage}

    def test_stage_from_notes(self):
        note = lambda h: {"notes": [{"type": "event", "headline": h}]}
        self.assertEqual(channel.cup_stage(note("NBA Cup - Group Play")), "group")
        self.assertEqual(channel.cup_stage(note("NBA Cup - Quarterfinals")), "qf")
        self.assertEqual(channel.cup_stage(note("NBA Cup - Semifinals")), "sf")
        self.assertEqual(channel.cup_stage(note("NBA Cup - Championship")), "final")
        self.assertEqual(channel.cup_stage({}), "")
        self.assertEqual(channel.cup_stage(note("Mexico City Game")), "")

    def test_preview_quarterfinal(self):
        g = self.cup("qf", home=True, abbr="MEM", tip="2026-12-06T03:00:00+00:00")
        text = channel.preview_text(g, "ספורט 5", ("Available", ""))
        self.assertTrue(text.startswith("🏆 רבע גמר גביע ה-NBA, המנצחת עולה לחצי הגמר!\n\n"))
        self.assertIn("מארחים הלילה (5:00) את ממפיס", text)
        # ‏שורת פתיחה של איתמר לא מוחקת את הגביע
        self.assertTrue(channel.preview_text(g, None, ("Available", ""), "משהו").startswith("🏆"))
        self.assertEqual(channel.cup_label(g), "גביע ה-NBA · רבע הגמר")

    def test_preview_regular_unchanged(self):
        text = channel.preview_text(game(), None, ("Available", ""))
        self.assertNotIn("גביע", text)
        self.assertEqual(channel.cup_label(game()), "עונה סדירה")

    def test_final_text_advance_and_out(self):
        row = channel.deni_box(summary(deni=PLAYED))
        g = self.cup("qf", home=True, abbr="MEM")
        won = channel.final_text(g, 110, 100, 0, row, None).split("\n")
        self.assertEqual(won[0], "🏆 פורטלנד עולה לחצי הגמר של גביע ה-NBA!")
        self.assertTrue(won[1].startswith("דני בניצחון"))
        lost = channel.final_text(g, 100, 110, 0, row, None).split("\n")
        self.assertTrue(lost[0].endswith(" ונפרדת מגביע ה-NBA ברבע הגמר"))
        champ = channel.final_text(self.cup("final", neutral=True), 110, 100, 0, row, None)
        self.assertTrue(champ.startswith("🏆 פורטלנד זוכה בגביע ה-NBA!"))
        self.assertIn("(הגמר לא נספר בסטטיסטיקה של העונה)", champ)
        group = channel.final_text(self.cup("group"), 110, 100, 0, row, None)
        self.assertTrue(group.startswith("דני בניצחון"))

    def test_next_game_line(self):
        nxt = self.cup("qf", home=True, abbr="MEM", tip="2026-12-06T03:00:00+00:00")
        self.assertEqual(channel.next_game_line(nxt),
                         "משחק הבא בין שבת לראשון (5:00) נגד ממפיס (בבית), רבע גמר גביע ה-NBA🏆")

    def test_week_text(self):
        g = self.cup("qf", home=True, abbr="MEM", tip="2026-12-06T03:00:00+00:00")
        self.assertIn("· רבע גמר גביע ה-NBA🏆", channel.week_text([(g, None)]))
        self.assertNotIn("גביע", channel.week_text([(self.cup("group"), None)]))


class AllStar(unittest.TestCase):
    def run_at(self, state, when):
        sent = []
        with mock.patch.object(channel, "tg", lambda m, p, *a: sent.append(p["text"])), \
                mock.patch.object(channel, "save_state", lambda s: None):
            channel.allstar_phase(state, dt.datetime.fromisoformat(when))
        return sent

    def test_open_once_in_window(self):
        state = {}
        self.assertEqual(self.run_at(state, "2026-12-15T16:59Z"), [])
        sent = self.run_at(state, "2026-12-15T17:04Z")
        self.assertEqual(len(sent), 2)
        self.assertIn("https://www.nba.com/vote", sent[0])
        self.assertIn("https://t.me/DeniAvdijaUpdates", sent[0])
        self.assertIn("2,202,605", sent[1])
        self.assertEqual(self.run_at(state, "2026-12-15T17:09Z"), [])
        self.assertEqual(self.run_at({}, "2026-12-15T21:01Z"), [])

    def test_triple_days(self):
        posts = {k: (at, t) for k, at, t in channel.allstar_posts()}
        self.assertEqual(len(posts), 9)
        self.assertEqual(posts["x3-25.12"][0].hour, 12)   # ‏יום שישי
        self.assertEqual(posts["x3-22.12"][0].hour, 19)
        self.assertIn("עוד 5 ימים", posts["x3-22.12"][1])
        self.assertIn("האחרון", posts["x3-18.1"][1])
        self.assertEqual(len(self.run_at({}, "2027-01-05T17:30Z")), 1)

    def test_no_guillemets(self):
        for _, _, t in channel.allstar_posts():
            self.assertNotIn("«", t)
