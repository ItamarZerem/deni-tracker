#!/usr/bin/env python3
"""‏סיכום הלילה בנבא, בפרטי לאיתמר (לא בערוץ). ‏רץ מתוך channel.py, כל 5 דקות ב-GitHub.

‏כשכל משחקי הלילה נגמרו, נשלחות שתי הודעות:
  1. «🔥 שווה לראות תקציר»: רק שמות של משחקים שהסוף שלהם היה צמוד, בלי תוצאות ובלי הסבר.
     ‏אם אין כאלה: «אין משחק מומלץ הלילה».
  2. כל התוצאות, מוסתרות (tg-spoiler): רק לחיצה חושפת אותן.
‏פורטלנד לא נכללת באף אחת מהן (איתמר רואה את המשחקים שלה ממילא).
‏בשבת ויום טוב ההודעות מחכות לצאת השבת.

‏משחק «שווה» אם (לפי 5 הדקות האחרונות של הרבע הרביעי וההארכות):
  1. הגיע להארכה.
  2. נגמר בהפרש של 3 או פחות.
  3. בשתי הדקות האחרונות היה שוויון או מעבר יתרון.
  4. בשלוש הדקות האחרונות (עד 20 שניות לסיום) ההפרש לא עבר 5, והמשחק נגמר בהפרש של 6 לכל היותר.
  5. מהפך: קבוצה פיגרה ב-12 ומעלה ברבע הרביעי, וחזרה לפיגור של 3 או פחות (או ליתרון).

⛔ ‏הלוג של Actions ציבורי: לא מדפיסים שום דבר חוץ מ«נשלח».
"""
import datetime as dt
import html
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import tracker

NY = ZoneInfo("America/New_York")
SKIP_TEAMS = {"POR"}
DAY_SHIFT = dt.timedelta(hours=8)   # ‏עד 8:00 בבוקר בניו יורק (15:00 בישראל) זה עוד «הלילה» של אתמול
SCOREBOARD = tracker.ESPN + "/scoreboard?dates={}"
SUMMARY = tracker.ESPN + "/summary?event={}"


def night_of(now: dt.datetime) -> dt.date:
    """‏תאריך המשחקים (לפי ESPN, בשעון ניו יורק) של «הלילה» האחרון."""
    return (now.astimezone(NY) - DAY_SHIFT).date()


def seconds(clock: str) -> float:
    m, _, s = clock.partition(":")
    return float(m) * 60 + float(s) if s else float(m)


def is_close(plays: list) -> bool:
    """‏plays: רשימה של (רבע, שניות שנותרו, בית פחות חוץ), לפי הסדר."""
    q4 = [p for p in plays if p[0] >= 4]
    if not q4:
        return False
    if any(p[0] > 4 for p in q4):
        return True                                            # 1. הארכה
    final = abs(q4[-1][2])
    if final <= 3:
        return True                                            # 2. הפרש קטן בסוף
    late = [p[2] for p in q4 if p[1] <= 120]
    if any(b == 0 or (a > 0) != (b > 0) for a, b in zip(late, late[1:])):
        return True                                            # 3. שוויון או מעבר יתרון
    last3 = [abs(p[2]) for p in q4 if 20 < p[1] <= 180]   # ‏בלי העבירות של הסוף
    if last3 and max(last3) <= 5 and final <= 6:
        return True                                            # 4. צמוד עד הסוף
    for sign in (1, -1):                                       # 5. מהפך (1: הבית, -1: החוץ)
        worst = 0
        for p in q4:
            d = sign * p[2]
            worst = min(worst, d)
            if worst <= -12 and d >= -3:
                return True
    return False


def plays_of(summary: dict) -> list:
    out = []
    for p in summary.get("plays") or []:
        try:
            out.append((int(p["period"]["number"]), seconds(p["clock"]["displayValue"]),
                        int(p["homeScore"]) - int(p["awayScore"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def games_of(board: dict) -> Optional[list]:
    """‏משחקי הלילה, או None אם יש משחק שעוד לא נגמר. ‏משחק שנדחה או בוטל - מושמט."""
    games = []
    for ev in board.get("events") or []:
        comp = ev["competitions"][0]
        st = comp["status"]["type"]
        if st.get("state") != "post":
            return None
        if not st.get("completed"):
            continue
        side = {c["homeAway"]: c for c in comp["competitors"]}
        games.append({
            "id": ev["id"],
            "tip": ev.get("date", ""),
            "home": side["home"]["team"]["abbreviation"], "away": side["away"]["team"]["abbreviation"],
            "hs": int(side["home"].get("score") or 0), "as": int(side["away"].get("score") or 0),
            "ot": max(0, int(comp["status"].get("period") or 4) - 4),
        })
    games.sort(key=lambda g: g["tip"])
    return [g for g in games if not {g["home"], g["away"]} & SKIP_TEAMS]


def pick_text(games: list, close: set, name: Callable[[str], str]) -> str:
    rows = [f"• {name(g['away'])} - {name(g['home'])}" for g in games if g["id"] in close]
    if not rows:
        return "🏀 אין משחק מומלץ הלילה"
    return "🔥 שווה לראות תקציר:\n" + "\n".join(rows)


def results_text(games: list, name: Callable[[str], str]) -> str:
    """‏HTML. ‏הכול בתוך tg-spoiler, כולל ההארכה."""
    rows = []
    for g in games:
        ot = "" if not g["ot"] else (" (הארכה)" if g["ot"] == 1 else f" ({g['ot']} הארכות)")
        rows.append(f"{name(g['away'])} {g['as']} - {g['hs']} {name(g['home'])}{ot}")
    return "📊 תוצאות הלילה (לחיצה חושפת):\n\n<tg-spoiler>" + html.escape("\n".join(rows)) + "</tg-spoiler>"


def build(day: dt.date, get: Optional[Callable] = None) -> Optional[tuple]:
    """‏(הודעת ההמלצה, הודעת התוצאות), או None אם הלילה עוד לא נגמר. ‏לילה בלי משחקים: ()."""
    get = get or tracker.get_json
    games = games_of(get(SCOREBOARD.format(day.strftime("%Y%m%d"))))
    if games is None:
        return None
    if not games:
        return ()
    close = {g["id"] for g in games if is_close(plays_of(get(SUMMARY.format(g["id"]))))}
    return games, close


def phase(state: dict, now: dt.datetime, send: Callable, save: Callable, name: Callable[[str], str]) -> None:
    """‏send(text, html: bool). ‏בודק את הלילה האחרון ואת זה שלפניו (אחרי שבת נשארים שני לילות)."""
    nt = state.setdefault("nightly", {})
    today = night_of(now)
    if "sent" not in nt:                      # ‏הפעלה ראשונה: לא שולחים על לילות שכבר עברו
        nt["sent"] = [today.isoformat()]
        save(state)
    if tracker.hold_until(now) is not None:
        return
    for day in (today - dt.timedelta(days=1), today):
        if day.isoformat() in nt["sent"]:
            continue
        got = build(day)
        if got is None:
            continue
        if got:
            games, close = got
            send(pick_text(games, close, name), False)
            send(results_text(games, name), True)
            print("נשלח")
        nt["sent"] = sorted(set(nt["sent"]) | {day.isoformat()})[-7:]
        save(state)
