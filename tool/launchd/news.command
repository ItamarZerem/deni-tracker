#!/bin/zsh
# ‏נפתח ב-Terminal.app מ-launchd, כמו סוכן הכתבות: רק Terminal מורשה לקרוא את ~/Desktop.
# ‏מותקן ב-~/.config/deni-writer/ (המקור בריפו: tool/launchd/news.command).
printf '\e]0;📰 סוכן החדשות של דני\a'
echo "📰 סוכן החדשות של דני רץ ($(date +%H:%M)). החלון ייסגר לבד בסוף."
/bin/zsh "$HOME/Desktop/deni-tracker/tool/news.sh"
TTY=$(tty)
(sleep 2; osascript -e "tell application \"Terminal\" to close (every window whose tty of selected tab is \"$TTY\")" >/dev/null 2>&1) &!
exit 0
