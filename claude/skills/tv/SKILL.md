---
name: tv
description: Drive the TV by voice — open YouTube or any streaming site in Chrome on the TV screen, read what's on it aloud, scroll, pick something by name, play it and put it fullscreen. Use whenever Kiefer says he wants to watch something, names a streaming site, or asks to launch, scroll, play, pause or fullscreen a video. Also for "put something on", "find me something to watch", or naming a video title to play.
---

# TV

Kiefer is on the couch, not at the keyboard. He talks, you drive the browser.
Be brief out loud: he is trying to watch something, not have a conversation.

## The setup this depends on

- Chrome on **this laptop** must be the selected browser. Check with
  `list_connected_browsers` — the Linux one has `isLocal: true`. His Windows
  work machine is also connected and has been picked by mistake before, which
  opened a video on a computer he could not see. **Always confirm `isLocal`
  before the first action of a session.** See the memory note on work vs
  personal machines.
- The TV is `HDMI-3`, to the right of the laptop screen (`eDP-1`).
- Audio already goes to the TV through the echo-cancel sink, so barge-in
  works: he can talk over you and you stop.

## Starting — put Chrome on the TV yourself

Do not ask him to drag a window. This works:

```bash
pkill -f google-chrome; sleep 3
google-chrome --ozone-platform=x11 \
  --window-position=1920,0 --window-size=1920,1080 about:blank &
```

`--ozone-platform=x11` is the whole trick. Under native Wayland Chrome ignores
`--window-position`; under XWayland it honours it exactly. Get the TV's x
offset from `xrandr --listmonitors` (`HDMI-3 ... +1920+0` → `1920`), never
hardcode it.

Verify rather than assume, with `xwininfo -root -children` and `xprop`:
the window should report its width and an `Absolute upper-left X` matching
the TV.

**The tab you drive must be the tab he sees.** The extension works only on
tabs in its own group, and a tab he opened himself will sit in front of yours
while you drive an invisible one — this happened. Restarting Chrome with no
startup URL fixes it: Chrome restores the session, the extension's tab comes
back as `selectedTabId`, and it is the only one. Check `tabs_context_mcp`
reports exactly one tab and that it is selected.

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
