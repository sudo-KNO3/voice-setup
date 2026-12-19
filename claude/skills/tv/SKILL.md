---
name: tv
description: Drive the TV by voice — open YouTube or any streaming site in Chrome on the TV screen, read what's on it aloud, scroll, pick something by name, play it and put it fullscreen. Use whenever Kiefer says he wants to watch something, names a streaming site, or asks to launch, scroll, play, pause or fullscreen a video. Also for "put something on", "find me something to watch", or naming a video title to play.
---

# TV

Kiefer is on the couch, not at the keyboard. He talks, you drive the browser.
Be brief out loud: he is trying to watch something, not have a conversation.

## Rule zero: never drive the work machine

Before **every** browser action — not once per session — call
`list_connected_browsers` and confirm the entry with `isLocal: true` also has
`inUse: true`. If it does not, `select_browser` with the local `deviceId`
first. Then act.

This is not caution for its own sake. It has gone wrong twice. The second
time, **restarting the local Chrome silently handed control back to his
Windows work machine**: killing Chrome drops the extension's connection, the
reconnect is a new connection, and the session's selection falls back to the
other browser with no warning at all. `tabs_context_mcp` kept returning a
stale tab id from before the restart, so everything looked fine while tabs
opened on his work computer. His words: "stop driving my fucking work
machine."

So: **after any Chrome restart, re-select before doing anything else.**

## Trust the real screen, not the extension

The extension's screenshots show page content only — no tab strip, no window
frame — so they cannot tell you whether what you are driving is what he sees.
Twice I read him a page that was not on his screen. Capture the real window:

```bash
# find the window
for id in $(xwininfo -root -children | grep -oiE '^\s+0x[0-9a-f]+'); do
  xprop -id $id WM_CLASS | grep -qi Google-chrome && xwininfo -id $id | grep -q '1920' && WID=$id
done
xwd -id $WID -out /tmp/c.xwd
ffmpeg -loglevel error -y -i /tmp/c.xwd -frames:v 1 /tmp/c.png   # Pillow cannot read xwd
```

Then read `/tmp/c.png`. It shows the tab strip, so you can see which tab is
actually in front. GNOME's screenshot D-Bus is blocked (`AccessDenied`), and
`grim`, `import` and `scrot` are not installed.

## The rest of the setup

- The TV is `HDMI-3`, to the right of the laptop screen (`eDP-1`).
- Audio goes to the TV through the echo-cancel sink, so barge-in works: he
  can talk over you and you stop.

## Starting — put Chrome on the TV yourself

Do not ask him to drag a window. This works:

```bash
pkill -x chrome; sleep 3; pkill -9 -x chrome; sleep 2   # see the warning below
google-chrome --ozone-platform=x11 \
  --window-position=1920,0 --window-size=1920,1080 &
```

**`pkill -f google-chrome` does not kill Chrome.** The processes are
`/opt/google/chrome/chrome`, which contains `google/chrome`, not
`google-chrome`, so the pattern matches nothing and the command silently
succeeds. Every "restart" then stacks another window on the last, which is
exactly how a pile of stray `about:blank` windows appeared and sent me
chasing a session-restore ghost that did not exist. Use `pkill -x chrome`
and **verify** with `pgrep -xc chrome` before relaunching.

Pass no startup URL. Passing one puts that page in the session and it keeps
coming back.

`--ozone-platform=x11` is the whole trick. Under native Wayland Chrome ignores
`--window-position`; under XWayland it honours it exactly. Get the TV's x
offset from `xrandr --listmonitors` (`HDMI-3 ... +1920+0` → `1920`), never
hardcode it.

Verify rather than assume, with `xwininfo -root -children` and `xprop`:
the window should report its width and an `Absolute upper-left X` matching
the TV.

**Unsolved: the tab you drive may not be the tab he sees.** The extension
creates its own tab rather than adopting Chrome's startup tab, so the startup
tab stays in front — the window title reads `New Tab` while you drive YouTube
behind it. `tabs_context_mcp` only lists its own group, so it reports one tab
and looks fine. Confirm against the real window title with `xprop`, and if it
does not match the page you loaded, say so rather than reading out a screen
he cannot see.

These were tried and do not work:

| Attempt | Result |
| --- | --- |
| `--no-startup-window` | Chrome exits; no window keeps it alive |
| `background_mode.enabled` in Preferences | still exits |
| Startup tab that runs `window.close()` | closes the whole window, Chrome quits |
| `--remote-debugging-port` to close the tab | refused on the default profile; needs its own `--user-data-dir` |
| `window.focus()` in the driven tab | reports foreground, window title unchanged |

Until there is a real fix, one click on the tab from him settles it.

Then `navigate`, and say nothing until the page is up.

## Zoom out for couch distance

YouTube at full zoom shows very little from a sofa. After loading:

```js
document.documentElement.style.zoom = '0.67'
```

via `javascript_tool`. Chrome's own zoom shortcuts (`ctrl+-`) are blocked by
the `computer` tool, and page zoom is reset by a navigation, so re-apply it
after each one.

## Reading a page to him

Take a screenshot at `scale: 0.5` — enough to read titles, a quarter of the
tokens. Then say the options as a short numbered list, **titles only**.
Channel names, view counts and ages are noise unless he asks.

Three to five at a time. Never read a whole page. If nothing appeals, scroll
and read the next few.

## Picking something

He will name it loosely and the transcription will be imperfect: "that Carney
one", "the Canada video", half a title. Match on meaning, not on string
equality. `find` with a natural-language query is usually better than hunting
coordinates in a screenshot.

If two things plausibly match, ask which — one short question. If only one
does, just play it.

## Playing

After clicking a video, put it fullscreen: click the player once to focus it,
then `key` with `f`. Confirm in four words or fewer ("Playing it now").

Then **stop talking.** Do not narrate, do not ask how it is, do not offer
related videos. He is watching. Say nothing until he speaks.

## Controls he will ask for

| He says | Do |
| --- | --- |
| pause / stop / play | `key` `space` on the player |
| skip the ad | find and click the skip button; if it is not clickable yet, say "not yet" and wait |
| fullscreen / exit fullscreen | `key` `f` |
| back | `navigate` with `url: "back"` |
| louder / quieter | `key` arrow up / down on the player |
| next / another one | back to the list, read the next few |

## Don'ts

- Never sign in, enter a password, or accept a payment or subscription
  prompt. Tell him it needs him and stop.
- Decline cookie and consent banners rather than accepting them.
- Do not close tabs he is watching. Only close ones you opened and finished
  with.
- Do not click anything that spends money.

## Known limits — say these plainly rather than pretending

- A video he opens from your click plays in the tab the extension controls.
  If he opens something himself in a different window, call
  `tabs_context_mcp` again before acting, or you will drive the wrong tab.
- Transcription of titles he says back is rough. Match on meaning.
