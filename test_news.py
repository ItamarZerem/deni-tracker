"""בדיקות לסוכן החדשות ולחלק שלו בשער, בלי רשת ובלי Claude."""
import datetime as dt
import os
import tempfile
import unittest
from unittest import mock

from test_writer import load

gate = load("writer_gate", "tool/launchd/writer_gate.py")
news = load("news", "tool/news.py")

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
H = dt.timedelta(hours=1)


def item(title, hours_ago=1, source="ESPN"):
    return {"title": title, "source": source, "date": (NOW - hours_ago * H).isoformat(),
            "link": "https://news.google.com/x", "text": ""}


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Blazers open to trading Deni Avdija - ESPN</title><source url="https://espn.com">ESPN</source>
<pubDate>Wed, 18 Nov 2026 08:00:00 GMT</pubDate><link>https://news.google.com/a</link>
<description>&lt;a href="x"&gt;Blazers&lt;/a&gt; open</description></item>
<item><title>bad date</title><pubDate>whenever</pubDate></item>
</channel></rss>"""


class Gate(unittest.TestCase):
    def test_feed_items(self):
        items = gate.feed_items(RSS)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Blazers open to trading Deni Avdija")
        self.assertEqual(items[0]["source"], "ESPN")
        self.assertEqual(items[0]["text"], "Blazers open")

    def test_noise(self):
        for t in ("Trail Blazers vs. Timberwolves prediction, odds, picks", "Blazers 117-101 Wolves",
                  "Deni Avdija props tonight", "Is Deni Avdija playing tonight?", "3 takeaways from Blazers loss",
                  "דני אבדיה קלע 25 נקודות", "פורטלנד הפסידה למינסוטה", "Deni Avdija somehow gets the and-1 to fall",
                  "עשה את שלו: דני אבדיה הצטיין בהפסד פורטלנד למינסוטה"):
            self.assertFalse(gate.news_wanted(item(t), NOW), t)
        for t in ("Blazers exploring Deni Avdija trade", "Deni Avdija named Western Conference Player of the Week",
                  "דני אבדיה ייעדר שבועיים", "Deni Avdija on his journey from Herzliya"):
            self.assertTrue(gate.news_wanted(item(t), NOW), t)
        self.assertFalse(gate.news_wanted(item("Blazers exploring Deni Avdija trade", hours_ago=60), NOW))

    def test_return_from_injury(self):
        for t in ("Ja Morant set to return tonight vs. Pelicans", "Ja Morant (hamstring) cleared to play against Pelicans",
                  "ג'ה מוראנט חוזר הלילה לפורטלנד"):
            self.assertTrue(gate.news_wanted(item(t), NOW), t)
        for t in ("Ja Morant returns as Blazers beat Pelicans 120-110", "Morant scores 30 in return",
                  "מוראנט חזר וקלע 30 נקודות"):
            self.assertFalse(gate.news_wanted(item(t), NOW), t)

    def test_collect_first_run_only_marks_seen(self):
        state = {}
        gate.collect_news(state, NOW, [("Google News", item("Blazers exploring Deni Avdija trade"))])
        self.assertEqual(state["queue"], [])
        self.assertIn("blazers exploring deni avdija trade", state["seen"])

    def test_collect_dedup(self):
        state = {"seen": {}}
        fetched = [("Google News", item("Blazers exploring Deni Avdija trade")),
                   ("Hoops Rumors", item("Blazers Exploring Deni Avdija Trade!", source="")),
                   ("Google News", item("Blazers 117-101 Wolves"))]
        gate.collect_news(state, NOW, fetched)
        self.assertEqual(len(state["queue"]), 1)
        gate.collect_news(state, NOW + H, fetched)  # ‏בפעם הבאה כבר נראה
        self.assertEqual(len(state["queue"]), 1)
        gate.collect_news(state, NOW + 50 * H, [])  # ‏פריט ישן יוצא מהתור
        self.assertEqual(state["queue"], [])

    def test_due(self):
        q = [{**item("Deni Avdija named Player of the Week"), "key": "k"}]
        self.assertFalse(gate.news_due({"queue": []}, NOW))
        self.assertTrue(gate.news_due({"queue": q}, NOW))
        self.assertFalse(gate.news_due({"queue": q, "kicked": (NOW - 10 * dt.timedelta(minutes=1)).isoformat()}, NOW))
        full = [{"at": (NOW - H).isoformat(), "topic": "x"}] * 3
        self.assertFalse(gate.news_due({"queue": q, "posted": full}, NOW))
        trade = [{**item("Blazers trade Deni Avdija to Boston"), "key": "t"}]
        self.assertTrue(gate.news_due({"queue": trade, "posted": full}, NOW))
        urgent = [{"at": (NOW - H).isoformat(), "topic": "x", "urgent": True}] * 3
        self.assertTrue(gate.news_due({"queue": q, "posted": urgent}, NOW))

    def test_tick_every_two_hours(self):
        with mock.patch.object(gate, "news_running", return_value=False), \
                mock.patch.object(gate, "load_news", return_value={"checked": (NOW - H).isoformat()}), \
                mock.patch.object(gate.urllib.request, "urlopen") as net, \
                mock.patch.object(gate.subprocess, "run") as run:
            gate.news_tick(NOW)
        net.assert_not_called()
        run.assert_not_called()

    def test_new_feed_only_marks_seen(self):
        """‏פיד שנוסף אחרי ההתקנה (פורטלנד, 19.11.26) לא שופך לתור את מה שכבר יש בו."""
        old_url, new_url = gate.NEWS_FEEDS[0][1], gate.NEWS_FEEDS[3][1]
        feeds = [("A", old_url), ("B", new_url)]
        rss = lambda title: (b'<?xml version="1.0"?><rss><channel><item><title>' + title.encode() +
                             b'</title><pubDate>Wed, 18 Nov 2026 08:00:00 GMT</pubDate><link>https://x.com/a</link>'
                             b'</item></channel></rss>')
        for n, (title_old, title_new, queued) in enumerate((
                ("Deni Avdija signs extension", "Blazers trade Jerami Grant", 1),
                ("Deni Avdija named to Israel roster", "Blazers sign veteran guard", 3))):
            state = saved[-1] if n else {"seen": {}, "feeds": [old_url]}
            urls = iter([rss(title_old), rss(title_new)])
            resp = mock.MagicMock()
            resp.__enter__.return_value.read.side_effect = lambda: next(urls)
            saved = [] if not n else saved
            with mock.patch.object(gate, "NEWS_FEEDS", feeds), \
                    mock.patch.object(gate, "news_running", return_value=False), \
                    mock.patch.object(gate, "load_news", return_value=state), \
                    mock.patch.object(gate, "save_news", side_effect=lambda s: saved.append(s)), \
                    mock.patch.object(gate.urllib.request, "urlopen", return_value=resp), \
                    mock.patch.object(gate.subprocess, "run"):
                gate.news_tick(NOW + n * 3 * H)
            self.assertEqual([i["title"] for i in saved[-1]["queue"]][-1],
                             title_old if n == 0 else title_new)
            self.assertEqual(len(saved[-1]["queue"]), queued)
        self.assertIn(new_url, saved[-1]["feeds"])


POST = """<post>
<topic>Blazers exploring trade</topic>
<urgent>yes</urgent>
<item>פריט 2</item>
<source>ESPN</source>
<link>https://www.espn.com/nba/story/_/id/1</link>
<text>
פורטלנד בוחנת טרייד
לפי Shams Charania מ-ESPN, פורטלנד פתוחה להצעות על דני אבדיה לקראת דדליין הטריידים, אבל לא ממהרת למכור.
</text>
</post>"""


class Agent(unittest.TestCase):
    def test_parse(self):
        p = news.parse_posts("blah\n" + POST)
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0]["urgent"])
        self.assertEqual(p[0]["source"], "ESPN")
        self.assertEqual(p[0]["item"], 2)
        self.assertTrue(p[0]["text"].startswith("פורטלנד בוחנת טרייד\n"))
        self.assertEqual(news.parse_posts("אין כלום\n<nothing/>"), [])
        with self.assertRaises(RuntimeError):
            news.parse_posts("סתם טקסט")
        with self.assertRaises(RuntimeError):
            news.parse_posts("<post><text>קצר מדי</text></post>")

    def test_html(self):
        html = news.post_html("כותרת\nגוף <עם> סימנים", "ESPN", "https://x.com/a?b=1&c=2")
        self.assertTrue(html.startswith("<b>כותרת</b>\nגוף &lt;עם&gt; סימנים"))
        self.assertIn('href="https://x.com/a?b=1&amp;c=2"', html)

    def test_draft_publishable_by_button(self):
        """‏הכפתור ב-channel.art_answer מפרסם את מה שאחרי השורה הריקה הראשונה, בלי שורת האזהרה."""
        msg = news.draft_message("כותרת\nגוף", "ESPN", "https://x.com/a", "ג'מיני נכשל")
        visible = news.channel.html.unescape(news.re.sub(r"<[^>]+>", "", msg["text"]))
        out = news.channel.art_text(visible)
        self.assertTrue(out.startswith("<b>כותרת</b>"))
        self.assertIn("https://x.com/a", out)
        self.assertNotIn("ג'מיני", out)

    def test_triage(self):
        q = [{**item(t), "key": t} for t in ("a", "b", "c")]
        with mock.patch.object(news.writer, "run_claude", return_value="חושב...\n1, 3") as run:
            self.assertEqual([i["key"] for i in news.triage(q, {}, NOW)], ["a", "c"])
        self.assertEqual(run.call_args.kwargs, {"web": False, "model": "haiku"})
        with mock.patch.object(news.writer, "run_claude", return_value="none"):
            self.assertEqual(news.triage(q, {}, NOW), [])

    def test_good_link(self):
        it = {"link": "https://news.google.com/x", "site": "https://www.sport5.co.il", "title": "בפעם השנייה ברציפות: אבדיה הועמד לשחקן השבוע"}
        err = lambda code: news.urllib.error.HTTPError("u", code, "", {}, None)
        with mock.patch.object(news, "fetch", side_effect=err(403)):
            self.assertEqual(news.good_link("https://www.blazersedge.com/a", it), "https://www.blazersedge.com/a")
        feed = [{"title": "בפעם השנייה ברציפות: אבדיה הועמד לשחקן השבוע", "link": "https://www.sport5.co.il/a/1"}]
        def only_feed(url, timeout=20):
            if "blazersedge" in url:
                raise err(404)
            return b""
        with mock.patch.object(news, "fetch", side_effect=only_feed), mock.patch.object(news.writer, "parse_feed", return_value=feed):
            self.assertEqual(news.good_link("https://www.blazersedge.com/made-up", it), "https://www.sport5.co.il/a/1")
            self.assertEqual(news.site_link({**it, "site": "https://nba.sport5.co.il"}), "https://www.sport5.co.il/a/1")
        with mock.patch.object(news, "fetch", return_value=b""), mock.patch.object(news.writer, "parse_feed", return_value=[]):
            self.assertEqual(news.good_link("https://www.espn.com/a", it), "https://www.espn.com/a")
            self.assertEqual(news.good_link("", it), it["link"])  # ‏אין בפיד: נשארת ההפניה
            self.assertEqual(news.good_link("", {**it, "site": "https://www.espn.com"}), it["link"])

    def test_item_of(self):
        q = [{"k": 1}, {"k": 2}]
        self.assertEqual(news.item_of({"item": 2}, q), {"k": 2})
        self.assertEqual(news.item_of({"item": 9}, q), {"k": 1})

    def test_posted_today(self):
        il_midnight = dt.datetime(2026, 11, 17, 22, 30, tzinfo=UTC)  # 0:30 בישראל
        state = {"posted": [{"at": (il_midnight - H).isoformat(), "topic": "אתמול"},
                            {"at": il_midnight.isoformat(), "topic": "היום"},
                            {"at": NOW.isoformat(), "topic": "טרייד", "urgent": True}]}
        self.assertEqual(news.posted_today(state, NOW), 1)

    def test_update_state_keeps_gate_additions(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(news, "STATE", os.path.join(d, "n.json")):
            news.update_state(lambda s: s.update(queue=[{"key": "a"}, {"key": "b"}]))
            news.update_state(news.drop({"a"}, NOW, [{"at": NOW.isoformat(), "topic": "t"}]))
            s = news.load_state()
        self.assertEqual([i["key"] for i in s["queue"]], ["b"])
        self.assertEqual(len(s["posted"]), 1)


if __name__ == "__main__":
    unittest.main()
