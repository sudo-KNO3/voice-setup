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

## Starting — use the script, not the steps

`tv.sh` lives beside this file and encodes everything that went wrong before.

```bash
~/.claude/skills/tv/tv.sh start      # kill Chrome properly, place it on the TV
# -> then create the tab with tabs_context_mcp and navigate it
~/.claude/skills/tv/tv.sh tidy       # close Chrome's own startup tab
~/.claude/skills/tv/tv.sh shot       # capture the REAL window, tab strip and all
```

`start` reads the TV's geometry from `xrandr`, so it does not hardcode a
monitor, and refuses to launch if Chrome would not die. `tidy` only acts when
Chrome's startup tab is actually in front, so it can never close the tab he is
watching. `shot` writes a PNG — read it; it is the only honest view of what is
on his screen.

**How `tidy` can click at all:** `python-xlib`'s XTEST, already installed, and
Chrome is under XWayland so X11 input reaches it. No sudo, no xdotool.

## Where you may go

`sites.txt` beside this file lists allowed sites, one `<shortname> <url>` per
line. Read it at the start of a TV session. Today that is YouTube; he handles
his other streaming sites himself and does not want them wired in.

**Anything not in the file: ask first.** If he approves it, add the line.

Two sites were asked for and refused: `moviesq.com` and StreamEast, both
unlicensed. He accepted that. Do not re-offer them, do not treat their
absence as an oversight, and do not help reach them another way.

## Popups and overlays

He does not want to see them. After a page loads and after any click that
might spawn one:

- A **new tab or window** you opened: close it with `tabs_close_mcp`.
- A **modal or overlay** on the page: dismiss it. `find` the close or "No
  thanks" control and click it; prefer the page's own dismiss button over
  deleting nodes.
- **Cookie or consent banners:** decline, never accept.
- **Sign-in, subscribe or payment prompts:** do not interact. Say it needs him
  and stop.

Do not narrate any of this. Just clear it and carry on.

## Zoom out for couch distance

YouTube at full zoom shows very little from a sofa. After loading:

```js
document.documentElement.style.zoom = '0.67'
```

via `javascript_tool`. Chrome's own zoom shortcuts (`ctrl+-`) are blocked by
the `computer` tool, and page zoom is reset by a navigation, so re-apply it
after each one.

## Reading a page to him — LOOK, don't query

**Take a screenshot and read it with your eyes.** His instruction, after
watching me get it wrong: "I'd prefer if you looked instead of query text,
because you're probably going to be more correct in your inference if you
look at the screen."

He is right, and here is the case that proved it. He asked for a video called
"You should learn systems programming". A DOM query over
`ytd-video-renderer #video-title` found nothing, twice, and a quoted YouTube
search found nothing — so I told him it did not exist. It was sitting on the
home page the whole time, in the **Shorts** row, which uses entirely
different elements. One screenshot found it instantly.

So: `computer` screenshot at `scale: 0.45`–`0.55`, read it, say what you see.
Use `find` to get a `ref` for clicking once you have spotted the thing.
Treat a DOM query as a fallback, never as proof that something is absent.

Then say the options as a short list, **titles only**. Channel names, view
counts and ages are noise unless he asks. Three to five at a time; never read
a whole page. If nothing appeals, scroll and read the next few.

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

## fastcmd: take Claude out of the loop

Claude needs ~11 s of thinking per tool call, so "pause" spoken aloud landed
fifteen-odd seconds later even though the microphone heard it in two. For
playback controls that *is* the experience, and none of them need a model.

`fastcmd.py` tails the listener's transcript and presses YouTube's own
keyboard shortcut with XTEST — `k` play/pause, `m` mute, `f` fullscreen,
`j`/`l` skip. About two seconds end to end, with Claude not involved.

```bash
VOICE_HUD_TEE=/tmp/claude-1000/voice-tee.tsv \
  bash ~/.claude/plugins/voice-hud/listener.sh <phase> <heard> mic_ns 2 &
python3 ~/.claude/skills/tv/fastcmd.py /tmp/claude-1000/voice-tee.tsv &
```

The tee matters: the mod truncates the heard file every 1.2 s, so a tailer
racing it loses lines. `VOICE_HUD_TEE` is a second copy nobody truncates.

It only fires on phrases of **seven words or fewer**, so thinking aloud does
not trigger it, and it has a 3 s repeat guard. **Bare words must be matched**
— the first version required "play it" or "play the video" and sat there
while he said "Play!" at it.

Claude still handles everything else: searching, picking videos, navigating.

## Commands — fixed vocabulary, run them, don't improvise

He asked for this directly: "we should have a list of commands for this
website so you don't have to keep looking at shit." Match loosely on meaning,
then run the exact thing below. Do not screenshot first; do not explain.
Confirm in four words or fewer, or say nothing.

`$V` below means `const v = document.querySelector('video')`.

| He says | Do exactly this |
| --- | --- |
| pause / stop / hold on | `v.pause()` |
| play / unpause / resume / go | `await v.play()` |
| mute | `v.muted = true` |
| unmute / sound / audio | `v.muted = false; v.volume = 1` — and if he says the **tab** is muted, that is Chrome's own per-tab mute, which JavaScript cannot touch: open the video in a **new tab** and close the old one. Tab mute does not carry over. Clicking the tab's speaker icon by coordinates is unreliable. |
| louder / quieter | `v.volume = Math.min(1, v.volume + 0.2)` / `Math.max(0, v.volume - 0.2)` |
| fullscreen | `find` the `Full screen (f)` button and click it — `requestFullscreen()` from script is refused, it needs a real gesture |
| exit fullscreen | `document.exitFullscreen()` |
| skip forward / back N | `v.currentTime += N` (default 10) |
| restart it | `v.currentTime = 0` |
| home / homepage | `navigate` to `https://www.youtube.com`, then re-apply zoom |
| back | `navigate` with `url: "back"` — he prefers this to going home, it keeps the videos he was looking at |
| search X | `navigate` to `https://www.youtube.com/results?search_query=<X urlencoded>` |
| scroll / more | `window.scrollBy({top: Math.round(innerHeight*0.85), behavior:'smooth'})` |
| scroll up / back up | same with a negative top |
| top | `window.scrollTo({top:0, behavior:'smooth'})` |
| skip the ad | `find` the skip button and click; if not clickable yet say "not yet" and wait |

**After any navigation, re-apply the zoom** (`document.documentElement.style.zoom='0.5'`) — a page load resets it.

**Clear the zoom BEFORE going fullscreen, and exit fullscreen first if you
are already in it.** The CSS zoom applies to the fullscreen element too, so a
video goes fullscreen at half size in the corner — he described it as "half
loaded". Clearing the zoom while already fullscreen leaves a stale layout
with the picture off to one side, so the order matters:

```js
if (document.fullscreenElement) await document.exitFullscreen()
document.documentElement.style.zoom = ''
```

then click the player's `Full screen (f)` button, then `v.play()`. Re-apply
the zoom when you come back to a listing page.

**Clicking the player pauses it.** Clicking to focus and then pressing `f`
leaves the video paused; call `v.play()` afterwards, or use the fullscreen
button instead.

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
