#!/usr/bin/env bash
# Put Chrome on the TV and keep it tidy, so the tab Claude drives is the tab
# Kiefer sees. Needs no sudo: it drives X11 through python-xlib's XTEST, which
# reaches Chrome because Chrome is launched under XWayland.
#
#   tv.sh start   kill Chrome properly, relaunch it positioned on the TV
#   tv.sh tidy    close Chrome's own startup tab, leaving only Claude's
#   tv.sh shot    capture the real window (tab strip included) to a PNG
#
# Between `start` and `tidy`, Claude creates its tab with the browser tools
# and navigates it. `tidy` then removes the spare.
set -uo pipefail

CMD="${1:-}"
SHOT="${TV_SHOT:-/tmp/claude-1000/tv-window.png}"

# --- which monitor is the TV -------------------------------------------------
tv_geometry() {
  # "HDMI-3 1920/1600x1080/900+1920+0" -> width 1920, x 1920
  xrandr --listmonitors 2>/dev/null | awk '/HDMI/ {
    split($3, a, "/"); w = a[1]
    n = split($3, b, "+"); x = b[n-1]
    print w, x; exit
  }'
}

# --- the real Chrome window, not a 10x10 or 200x200 decoy --------------------
chrome_window() {
  local id w
  for id in $(xwininfo -root -children 2>/dev/null | grep -oiE '^[[:space:]]+0x[0-9a-f]+' | tr -d ' '); do
    xprop -id "$id" WM_CLASS 2>/dev/null | grep -qi "Google-chrome" || continue
    w=$(xwininfo -id "$id" 2>/dev/null | awk '/^  Width/{print $NF}')
    [[ ${w:-0} -gt 1000 ]] && { echo "$id"; return 0; }
  done
  return 1
}

win_title() { xprop -id "$1" WM_NAME 2>/dev/null | sed 's/.*= "//;s/"$//'; }
win_x()     { xwininfo -id "$1" 2>/dev/null | awk '/Absolute upper-left X/{print $NF}'; }

case "$CMD" in

start)
  # `pkill -f google-chrome` matches NOTHING: the processes are
  # /opt/google/chrome/chrome, i.e. "google/chrome". The command then succeeds
  # having killed nothing and each relaunch stacks another window. Use -x.
  pkill -x chrome 2>/dev/null; sleep 3
  pkill -9 -x chrome 2>/dev/null; sleep 2
  # pgrep -xc already prints 0 when nothing matches (and exits 1), so a
  # `|| echo 0` here appends a SECOND zero and breaks the test.
  alive=$(pgrep -xc chrome 2>/dev/null); alive=${alive:-0}
  if [[ "$alive" -ne 0 ]]; then
    echo "tv: Chrome would not die; not starting another" >&2; exit 1
  fi

  read -r TVW TVX < <(tv_geometry)
  [[ -n "${TVW:-}" ]] || { echo "tv: no HDMI monitor found" >&2; exit 1; }

  # --ozone-platform=x11 is the whole trick: under native Wayland Chrome
  # ignores --window-position; under XWayland it honours it exactly.
  # Pass no URL -- a URL given here lands in the session and keeps returning.
  nohup google-chrome --ozone-platform=x11 \
      --window-position=${TVX},0 --window-size=${TVW},1080 \
      >/dev/null 2>&1 &
  sleep 7

  WID=$(chrome_window) || { echo "tv: no Chrome window appeared" >&2; exit 1; }
  echo "tv: Chrome on the TV at x=$(win_x "$WID"), width ${TVW}"
  ;;

tidy)
  WID=$(chrome_window) || { echo "tv: no Chrome window" >&2; exit 1; }
  TITLE="$(win_title "$WID")"

  # Guard: only act when Chrome's own startup tab is the one in front. If the
  # title is already the page Claude loaded, there is nothing to close -- and
  # closing then would shut the tab he is watching.
  if [[ "$TITLE" != "New Tab"* ]]; then
    echo "tv: front tab is '$TITLE'; nothing to tidy"; exit 0
  fi

  WX=$(win_x "$WID")
  # Click the first tab to be sure it is the active one, then ctrl+w. Safer
  # than aiming at the close x, whose position moves with the tab count.
  python3 - "$WX" <<'PY'
import sys, time
from Xlib import X, XK, display
from Xlib.ext import xtest

win_x = int(sys.argv[1])
d = display.Display()
d.screen().root.warp_pointer(win_x + 150, 21)   # first tab, title area
d.sync(); time.sleep(0.3)
xtest.fake_input(d, X.ButtonPress, 1);   d.sync(); time.sleep(0.08)
xtest.fake_input(d, X.ButtonRelease, 1); d.sync(); time.sleep(0.5)

ctrl = d.keysym_to_keycode(XK.string_to_keysym("Control_L"))
w    = d.keysym_to_keycode(XK.string_to_keysym("w"))
xtest.fake_input(d, X.KeyPress,   ctrl); d.sync()
xtest.fake_input(d, X.KeyPress,   w);    d.sync(); time.sleep(0.05)
xtest.fake_input(d, X.KeyRelease, w);    d.sync()
xtest.fake_input(d, X.KeyRelease, ctrl); d.sync()
time.sleep(0.8)
print("tv: closed the startup tab")
PY
  echo "tv: front tab is now '$(win_title "$WID")'"
  ;;

shot)
  WID=$(chrome_window) || { echo "tv: no Chrome window" >&2; exit 1; }
  TMP="$(mktemp -u /tmp/tvshot-XXXX.xwd)"
  xwd -id "$WID" -out "$TMP" 2>/dev/null || { echo "tv: xwd failed" >&2; exit 1; }
  # Pillow cannot read xwd; ffmpeg can.
  ffmpeg -loglevel error -y -i "$TMP" -frames:v 1 "$SHOT" 2>/dev/null
  rm -f "$TMP"
  echo "$SHOT"
  ;;

*)
  sed -n '2,12p' "$0"; exit 2 ;;
esac
