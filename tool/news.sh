#!/bin/zsh
# ‏ריצה אחת של סוכן החדשות. ‏השער (writer_gate.py) מפעיל אותה רק כשיש פריטים חדשים בתור.
# ‏קוקפיט מזהה ריצה לפי הנתיב של הקובץ הזה, ואת היומן לפי השם «YYYY-MM-DD_HHMM_news.log».
# ‏⛔ היומן מוצג בעמוד הסוכנים, ולכן הוא ניטרלי: בלי כותרות ובלי תוכן.
ROOT=${0:A:h:h}
LOG_DIR=$HOME/Library/Logs/deni-news
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/$(date +%Y-%m-%d_%H%M)_news.log"
exec >>"$LOG" 2>&1
echo "=== $(date) · news ==="
caffeinate -i /usr/bin/python3 -u "$ROOT/tool/news.py"
EXIT=$?
echo "=== סיום $(date) · יציאה $EXIT ==="
exit $EXIT
