#!/usr/bin/python3
"""השער של סוכן הכתבות: מחליט מתי לרוץ, לפי לוח המשחקים.

מותקן ב-~/.config/deni-writer/gate.py (המקור כאן בריפו), כי macOS חוסם משימת launchd מלקרוא את
~/Desktop. לכן הקובץ עומד בפני עצמו, בלי ייבוא מהריפו ובלי תלויות.

  gate.py tick          launchd מריץ כל 10 דקות: מעדכן את next_run ואת missed.log, ומפעיל את הסוכן אם הגיע הזמן
  gate.py pick          מה הסוכן צריך לכתוב עכשיו: «<mode> <gameId>», או כלום
  gate.py begin <key>   ניסיון התחיל
  gate.py done <key>    הכתבה פורסמה, או שנשלחה טיוטה
  gate.py news          בדיקת החדשות עכשיו, בלי לחכות לשעתיים (בלי להפעיל את הסוכן)

החדשות: פעם בשעתיים השער קורא את הפידים (בלי Claude), מסנן סיכומי משחקים, הימורים ומה שכבר נראה,
ושומר את מה שנשאר ב-news.json. רק אם נשאר משהו הוא מפעיל את סוכן החדשות (tool/news.py).

⛔ איתמר רואה את הטרמינל ואת עמוד הסוכנים: השער קורא מהלוח רק זמנים ו«הסתיים», ולא תוצאות.
"""
import datetime as dt
import email.utils
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HOME = os.path.expanduser("~")
BASE = os.environ.get("DENI_WRITER_HOME", os.path.join(HOME, ".config/deni-writer"))
LOGS = os.environ.get("DENI_WRITER_LOGS", os.path.join(HOME, "Library/Logs/deni-writer"))
STATE = os.path.join(BASE, "state.json")
LABEL = "com.itamar.deni-writer"

ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ESPN_WEB = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba"
PLAYER_ID = "4683021"
HEBCAL = "https://www.hebcal.com/shabbat?cfg=json&geonameid=281184&M=on"

H = dt.timedelta(hours=1)
PREVIEW_AT = -7 * H        # הכתבה שלפני המשחק: 7 שעות לפני הפתיחה, כדי שאיתמר יאשר לפני השינה
RECAP_AT = 6 * H           # הסיכום: 6 שעות אחרי הפתיחה, כשרוב הכתבות כבר בחוץ
RECAP_UNTIL = 72 * H       # מחשב שהיה כבוי עדיין משלים סיכום עד 3 ימים אחרי המשחק
EARLY_PREVIEW = 24 * H     # הפעלה ידנית יכולה לכתוב כתבה מוקדם, עד יממה לפני המשחק
MISSED_KEEP = 24 * H       # כמה זמן מציגים כתבה שהוחמצה
RETRY_AFTER = dt.timedelta(minutes=30)
MAX_ATTEMPTS = 3
RECAP_LATE = 2 * H         # סיכום שלא נכתב שעתיים אחרי המועד נחשב לא רץ

NEWS_STATE = os.path.join(BASE, "news.json")
NEWS_LABEL = "com.itamar.deni-news"
NEWS_EVERY = 2 * H              # איתמר, 18.11.26: «לא בתדירות כל כך גבוהה», המק כבר עושה הרבה
NEWS_MAX_AGE = 48 * H
NEWS_RETRY = dt.timedelta(minutes=30)
NEWS_DAILY_CAP = 3              # כמו ב-news.py: מעבר לזה מפעילים רק על טרייד או חוזה
NEWS_SEEN_KEEP = 14 * 24 * H
GNEWS = "https://news.google.com/rss/search?q={}&hl={}&gl={}&ceid={}:{}"
NEWS_FEEDS = [
    ("Hoops Rumors", "https://www.hoopsrumors.com/players/deni-avdija/feed"),
    ("Google News", GNEWS.format(urllib.parse.quote('"Deni Avdija" when:2d'), "en-US", "US", "US", "en")),
    ("Google News", GNEWS.format(urllib.parse.quote('"דני אבדיה" when:2d'), "he", "IL", "IL", "he")),
    # ‏הקבוצה כולה (איתמר, 19.11.26): שמועות טרייד על שחקנים אחרים, החתמות, מאמן, פציעה ארוכה של שחקן מרכזי.
    # ‏⚠️ אחרי טרייד של דני - להחליף לקבוצה החדשה.
    ("Hoops Rumors", "https://www.hoopsrumors.com/portland-trail-blazers/feed"),
    ("Google News", GNEWS.format(urllib.parse.quote(
        '"Trail Blazers" (trade OR rumors OR contract OR extension OR signs OR waived OR injury OR coach OR owner) when:2d'),
        "en-US", "US", "US", "en")),
]
# ‏מה שהערוץ כבר מכסה, או שאינו חדשה. ‏Claude מחליט בסוף, זה רק כדי לא להפעיל אותו לחינם.
GAME_NOISE = re.compile(
    r"\d{2,3}\s*[-–]\s*\d{2,3}|\b(vs\.?|versus|against|game|games|preview|predictions?|picks?|odds|props?|"
    r"bet(s|ting)?|parlay|fantasy|dfs|how to watch|live|stream|recap|takeaways|observations|grades?|ratings|"
    r"box score|thread|highlights|tonight|injury (status|report|update)|listed|questionable|probable|doubtful|"
    r"ruled out|status|lineup|beats?|defeats?|wins?|loss|loses|lead(s|ing)?|scor(e|es|er|ing)|points|"
    r"rebounds|assists|double-double|triple-double|and-1|and 1|hoop|basket|dunk|foul|blocks?|buzzer)\b|"
    r"ניצח|הפסיד|הפסד|נעצר|תפקד|נכנע|גבר|חגג|נקודות|ריבאונד|אסיסט|נגד|מול|צפו|הלילה|הבוקר|משחק|קלע|שלש|מאני|המספרים|שידור|"
    r"בספק|מצבו",
    re.I)
NOISE_SOURCES = re.compile(r"rotowire|fantasy|sportsbook|covers|action network|pickswise|sportsline|dimers|"
                           r"numberfire|underdog|lineups|sportsgrid|oddsshark|betting", re.I)
URGENT = re.compile(r"\b(trade[sd]?|deal|sign(s|ed|ing)?|extension|contract|waive[sd]?|surgery|out indefinitely|"
                    r"weeks|MRI)\b|טרייד|הועבר|חוזה|הארכ|ניתוח|שבועות", re.I)

# ‏חזרה מפציעה (איתמר, 29.11.26: מוראנט) עוברת גם עם «tonight» או «vs», אבל לא סיכום של משחק עם תוצאה
RETURN = re.compile(r"\b(return(s|ing)?|back from|cleared to|set to make|make (his )?return)\b|חוזר|חזרה|יחזור|ישוב", re.I)
RESULT = re.compile(r"\d{2,3}\s*[-–]\s*\d{2,3}|\b(beats?|defeats?|wins?|win over|loss|loses|recap|highlights|takeaways|"
                    r"scor(e|es|ed|ing)|points)\b|ניצח|הפסיד|הפסד|נקודות|קלע", re.I)
TEAMS_HE = {
    "ATL": "אטלנטה", "BOS": "בוסטון", "BKN": "ברוקלין", "CHA": "שארלוט", "CHI": "שיקגו",
    "CLE": "קליבלנד", "DAL": "דאלאס", "DEN": "דנבר", "DET": "דטרויט", "GS": "גולדן סטייט",
    "HOU": "יוסטון", "IND": "אינדיאנה", "LAC": "הקליפרס", "LAL": "הלייקרס", "MEM": "ממפיס",
    "MIA": "מיאמי", "MIL": "מילווקי", "MIN": "מינסוטה", "NO": "ניו אורלינס", "NY": "ניו יורק",
    "OKC": "אוקלהומה סיטי", "ORL": "אורלנדו", "PHI": "פילדלפיה", "PHX": "פיניקס",
    "POR": "פורטלנד", "SAC": "סקרמנטו", "SA": "סן אנטוניו", "TOR": "טורונטו", "UTAH": "יוטה",
    "WSH": "וושינגטון",
}


def now_utc() -> dt.datetime:
    fake = os.environ.get("DENI_NOW")
    return parse_time(fake) if fake else dt.datetime.now(dt.timezone.utc)


def parse_time(s: str) -> dt.datetime:
    s = s.replace("Z", "+00:00")
    if len(s) == 22 and s[10] == "T":  # «2026-10-22T01:03+00:00»
        s = s[:16] + ":00" + s[16:]
    t = dt.datetime.fromisoformat(s)
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def load_state(now: dt.datetime) -> dict:
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        # הריצה הראשונה: לא משלימים כתבות למשחקים שהיו לפני ההתקנה
        return {"since": now.isoformat(), "done": {}, "tries": {}}


def save_state(state: dict) -> None:
    os.makedirs(BASE, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE)


def fetch_games() -> list:
    team = get_json(f"{ESPN_WEB}/athletes/{PLAYER_ID}")["athlete"]["team"]["id"]
    games = {}
    for st in (2, 3, 5):
        try:
            data = get_json(f"{ESPN}/teams/{team}/schedule?seasontype={st}")
        except Exception:
            continue
        for e in data.get("events", []):
            c = e["competitions"][0]
            them = next(x for x in c["competitors"] if x["team"]["id"] != team)
            games[e["id"]] = {
                "id": e["id"], "tip": parse_time(e["date"]), "them": them["team"]["abbreviation"],
                "over": bool(c.get("status", {}).get("type", {}).get("completed")),
            }
    return sorted(games.values(), key=lambda g: g["tip"])


def jobs(games: list) -> list:
    out = []
    for g in games:
        out.append({"key": f"{g['id']}-preview", "mode": "preview", "game": g,
                    "at": g["tip"] + PREVIEW_AT, "until": g["tip"]})
        out.append({"key": f"{g['id']}-recap", "mode": "recap", "game": g,
                    "at": g["tip"] + RECAP_AT, "until": g["tip"] + RECAP_UNTIL})
    return out


def in_window(j: dict, now: dt.datetime) -> bool:
    if not j["at"] <= now <= j["until"]:
        return False
    return j["mode"] != "recap" or j["game"]["over"]  # משחק שנדחה עוד לא נגמר


def due_auto(j: dict, state: dict, now: dt.datetime) -> bool:
    """הגיע הזמן להפעיל את הסוכן לבד."""
    if j["key"] in state["done"] or not in_window(j, now) or j["at"] < parse_time(state["since"]):
        return False
    t = state["tries"].get(j["key"], {})
    if t.get("n", 0) >= MAX_ATTEMPTS:
        return False
    return not t.get("last") or now - parse_time(t["last"]) >= RETRY_AFTER


def pick_job(all_jobs: list, state: dict, now: dt.datetime):
    """מה לכתוב כשהסוכן מופעל: קודם מה שהגיע זמנו (גם אם נכשל שלוש פעמים, כי הפעלה ידנית
    היא ניסיון נוסף), ואם אין, הפעלה ידנית כותבת סיכום של משחק שנגמר או כתבה מוקדמת."""
    open_jobs = [j for j in all_jobs if j["key"] not in state["done"]]
    for j in open_jobs:
        if in_window(j, now) and j["at"] >= parse_time(state["since"]):
            return j
    for j in reversed(open_jobs):
        if j["mode"] == "recap" and j["game"]["over"] and j["game"]["tip"] <= now <= j["until"]:
            return j
    for j in open_jobs:
        if j["mode"] == "preview" and now < j["until"] <= now + EARLY_PREVIEW:
            return j
    return None


def shabbat_ranges() -> list:
    """[(התחלה, סוף)] מ-Hebcal: שעה לפני הדלקת נרות עד 10 דקות אחרי ההבדלה, כמו ב-tracker.py."""
    items = get_json(HEBCAL)["items"]
    candles = [parse_time(i["date"]) for i in items if i["category"] == "candles"]
    havdalah = [parse_time(i["date"]) for i in items if i["category"] == "havdalah"]
    out = []
    for c in candles:
        after = [h for h in havdalah if h > c]
        if after:
            out.append((c - H, after[0] + dt.timedelta(minutes=10)))
    return out


def rough_shabbat(t: dt.datetime) -> bool:
    """כשאין Hebcal: שישי מ-14:00 עד מוצ״ש 20:30, בקירוב בשעון ישראל (UTC+2)."""
    il = t.astimezone(dt.timezone(2 * H))
    return (il.weekday() == 4 and il.hour >= 14) or (il.weekday() == 5 and (il.hour, il.minute) < (20, 30))


def is_shabbat(t: dt.datetime, ranges) -> bool:
    if ranges is None:
        return rough_shabbat(t)
    return any(a <= t < b for a, b in ranges)


def missed_lines(all_jobs: list, state: dict, now: dt.datetime, ranges) -> list:
    """מה היה צריך להיכתב ולא נכתב. כתבה שנפלה על שבת היא החלטה, לא תקלה, ולכן לא מסומנת."""
    since = parse_time(state["since"])
    out = []
    for j in all_jobs:
        if j["key"] in state["done"] or j["at"] < since or is_shabbat(j["at"], ranges):
            continue
        name = TEAMS_HE.get(j["game"]["them"], j["game"]["them"])
        tries = state["tries"].get(j["key"], {}).get("n", 0)
        why = "הריצות נכשלו" if tries >= MAX_ATTEMPTS else "המחשב היה כבוי או רדום"
        if j["mode"] == "preview" and j["until"] < now <= j["until"] + MISSED_KEEP:
            out.append(f"הכתבה לפני המשחק מול {name} לא נכתבה: {why}")
        elif j["mode"] == "preview" and tries >= MAX_ATTEMPTS and j["at"] <= now <= j["until"]:
            out.append(f"הכתבה לפני המשחק מול {name} נכשלה. אפשר להפעיל ידנית.")
        elif (j["mode"] == "recap" and j["game"]["over"] and j["at"] + RECAP_LATE <= now <= j["until"]
              and not is_shabbat(now, ranges)):
            out.append(f"הסיכום של המשחק מול {name} עוד לא נכתב: {why}. אפשר להפעיל ידנית.")
    return out


def next_run(all_jobs: list, state: dict, now: dt.datetime):
    future = [j["at"] for j in all_jobs if j["at"] > now and j["key"] not in state["done"]]
    return min(future) if future else None


def write_text(name: str, text: str) -> None:
    os.makedirs(LOGS, exist_ok=True)
    path = os.path.join(LOGS, name)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def writer_running() -> bool:
    return subprocess.run(["/usr/bin/pgrep", "-f", "tool/writer.sh"], capture_output=True).returncode == 0


def tick() -> None:
    now = now_utc()
    state = load_state(now)
    if not os.path.exists(STATE):
        save_state(state)
    all_jobs = jobs(fetch_games())
    try:
        ranges = shabbat_ranges()
    except Exception:
        ranges = None
    write_text("missed.log", "\n".join(missed_lines(all_jobs, state, now, ranges)))
    nxt = next_run(all_jobs, state, now)
    write_text("next_run", str(int(nxt.timestamp() * 1000)) if nxt else "")
    if is_shabbat(now, ranges):
        return
    try:
        news_tick(now)
    except Exception as e:
        print(f"בדיקת החדשות נכשלה ({type(e).__name__})", flush=True)
    if writer_running():
        return
    if any(due_auto(j, state, now) for j in all_jobs):
        subprocess.run(["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)


def feed_items(data: bytes) -> list:
    """‏RSS: [{"title", "source", "date", "link", "text"}]. ‏ב-Google News הכותרת היא «כותרת - מקור»."""
    out = []
    for node in ET.fromstring(data).iter("item"):
        get = lambda tag: (node.findtext(tag) or "").strip()
        title, source = re.sub(r"\s+", " ", html.unescape(get("title"))), get("source")
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        try:
            when = email.utils.parsedate_to_datetime(get("pubDate"))
        except (TypeError, ValueError):
            continue
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", get("description")))).strip()
        out.append({"title": title, "source": source, "date": when.astimezone(dt.timezone.utc).isoformat(),
                    "link": get("link"), "text": text[:600],
                    "site": (node.find("source").get("url", "") if node.find("source") is not None else "")})
    return out


def news_key(title: str) -> str:
    return re.sub(r"\W+", " ", title.lower()).strip()[:90]


def news_wanted(item: dict, now: dt.datetime) -> bool:
    """‏טרייד, חוזה ופציעה ארוכה עוברים תמיד, וגם חזרה מפציעה שאינה סיכום משחק. ‏השאר: בלי מילים של משחק ובלי אתרי פנטזי והימורים."""
    if now - parse_time(item["date"]) > NEWS_MAX_AGE or NOISE_SOURCES.search(item.get("source", "")):
        return False
    title = item["title"]
    if RETURN.search(title) and not RESULT.search(title):
        return True
    return bool(URGENT.search(title)) or not GAME_NOISE.search(title)


def load_news() -> dict:
    try:
        with open(NEWS_STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_news(state: dict) -> None:
    os.makedirs(BASE, exist_ok=True)
    tmp = NEWS_STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, NEWS_STATE)


def collect_news(state: dict, now: dt.datetime, fetched: list) -> None:
    """‏מוסיף לתור פריטים חדשים שעברו את הסינון. ‏בפעם הראשונה רק מסמן הכול כ«נראה», כדי שלא יתפרסמו
    חדשות של היומיים האחרונים בבת אחת."""
    first = "seen" not in state
    seen = state.setdefault("seen", {})
    queue = state.setdefault("queue", [])
    for source, item in fetched:
        key = news_key(item["title"])
        if not key or key in seen:
            continue
        seen[key] = now.isoformat()
        if not first and news_wanted(item, now):
            queue.append({**item, "key": key, "source": item["source"] or source})
    state["queue"] = [i for i in queue if now - parse_time(i["date"]) <= NEWS_MAX_AGE]
    state["seen"] = {k: v for k, v in seen.items() if now - parse_time(v) <= NEWS_SEEN_KEEP}
    state["checked"] = now.isoformat()


def news_due(state: dict, now: dt.datetime) -> bool:
    """‏להפעיל את סוכן החדשות: יש תור, לא נוסה בחצי השעה האחרונה, ולא עברנו את התקרה (חוץ מטרייד)."""
    queue = state.get("queue", [])
    if not queue:
        return False
    if state.get("kicked") and now - parse_time(state["kicked"]) < NEWS_RETRY:
        return False
    il = dt.timezone(2 * H)
    today = sum(1 for p in state.get("posted", [])
                if not p.get("urgent") and parse_time(p["at"]).astimezone(il).date() == now.astimezone(il).date())
    return today < NEWS_DAILY_CAP or any(URGENT.search(i["title"]) for i in queue)


def news_running() -> bool:
    return subprocess.run(["/usr/bin/pgrep", "-f", "tool/news.sh"], capture_output=True).returncode == 0


def news_tick(now: dt.datetime, force: bool = False) -> None:
    if news_running():  # ‏הסוכן כותב לאותו קובץ
        return
    state = load_news()
    if force or not state.get("checked") or now - parse_time(state["checked"]) >= NEWS_EVERY:
        fetched = []
        # ‏פיד שנוסף עכשיו: מה שכבר יש בו רק מסומן «נראה», כמו בהתקנה הראשונה.
        known = state.setdefault("feeds", [url for _, url in NEWS_FEEDS[:3]] if "seen" in state else [])
        for source, url in NEWS_FEEDS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20) as r:
                    items = feed_items(r.read())
            except Exception:
                continue
            if url in known or "seen" not in state:
                fetched += [(source, i) for i in items]
            else:
                for i in items:
                    state["seen"].setdefault(news_key(i["title"]), now.isoformat())
            if url not in known:
                known.append(url)
        if fetched:
            collect_news(state, now, fetched)
        save_news(state)
    if force or not news_due(state, now):
        return
    state["kicked"] = now.isoformat()
    save_news(state)
    subprocess.run(["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/{NEWS_LABEL}"], capture_output=True)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    now = now_utc()
    if cmd == "tick":
        tick()
    elif cmd == "news":
        news_tick(now, force=True)
        print(f"בתור: {len(load_news().get('queue', []))}")
    elif cmd == "pick":
        j = pick_job(jobs(fetch_games()), load_state(now), now)
        if j:
            print(j["mode"], j["game"]["id"])
    elif cmd in ("begin", "done"):
        state = load_state(now)
        if cmd == "done":
            state["done"][sys.argv[2]] = now.isoformat()
        else:
            t = state["tries"].setdefault(sys.argv[2], {"n": 0})
            t.update(n=t["n"] + 1, last=now.isoformat())
        save_state(state)
    else:
        sys.exit("gate.py tick|pick|begin|done|news")


if __name__ == "__main__":
    main()
