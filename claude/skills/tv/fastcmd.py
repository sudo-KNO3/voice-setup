#!/usr/bin/env python3
"""Act on spoken playback commands without waiting for the model.

Claude takes roughly eleven seconds to think between tool calls, so "pause"
spoken aloud took fifteen-odd seconds to land even though the microphone
heard it in two. For pause/play/mute/fullscreen that is the whole experience,
and none of them need a model: match the word, press the key.

It tails the background listener's transcript file and sends the keystroke
straight to Chrome with XTEST (python-xlib). Chrome runs under XWayland, so
X11 input reaches it; nothing here needs sudo.

YouTube's own shortcuts are used, so this works on any YouTube page without
knowing anything about the DOM:
    k  play/pause      m  mute       f  fullscreen
    j  back 10s        l  forward 10s

    fastcmd.py <heard-file>

Deliberately narrow: only these commands, only when the phrase is short and
clearly an instruction. Anything else is left for Claude, who has context.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from Xlib import X, XK, display
from Xlib.ext import xtest

# Each entry: (regex over the lowered line, YouTube shortcut key, label).
# Order matters -- "unpause" must be tested before "pause".
COMMANDS: list[tuple[re.Pattern[str], str, str]] = [
    # Bare "play" matters: he said just "Play!" and the first version ignored
    # it because every alternative here needed a second word.
    (re.compile(r"\b(play|unpause|un-pause|resume|keep going|go on)\b"), "k", "play"),
    (re.compile(r"\b(pause|freeze|hold it|stop the video|stop it)\b"), "k", "pause"),
    (re.compile(r"\b(unmute|un-mute|sound on|audio on)\b"), "m", "unmute"),
    (re.compile(r"\b(mute|silence it|sound off)\b"), "m", "mute"),
    (re.compile(r"\b(full ?screen|fullscreen|make it big)\b"), "f", "fullscreen"),
    (re.compile(r"\b(skip (back|backward)|go back ten|rewind)\b"), "j", "back 10s"),
    (re.compile(r"\b(skip (ahead|forward)|forward ten)\b"), "l", "forward 10s"),
]

# A command is an instruction, not a passing mention inside a sentence.
# Seven was too loose: it fired on "or me saying the word pause", which was
# him talking ABOUT the word. A real command is short and leads the phrase.
MAX_WORDS = 4
# Politeness and filler that may come before the command word.
LEAD = re.compile(r"^(ok|okay|hey|yo|now|claude|please|can you|could you|just)\s+")
# Talking about a command rather than giving one.
META = re.compile(r"\b(saying|said|say|says|the word|word pause|word play|spelled)\b")

# Since the listener switched to silence segmentation, an utterance is a
# whole thought, not a 2s sliver -- a short-phrase rule almost never matches
# now. So also accept an explicit imperative anywhere in a longer sentence:
# "I'm going to give you the command, pause the video." should fire.
PHRASES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\b(unpause|resume)\s+(the\s+)?(video|it|that)\b"), "k", "play"),
    (re.compile(r"\bplay\s+(the\s+)?(video|it|that)\b"), "k", "play"),
    (re.compile(r"\bpause\s+(the\s+)?(video|it|that)\b"), "k", "pause"),
    (re.compile(r"\bunmute\s+(the\s+)?(video|it|that|tab)\b"), "m", "unmute"),
    (re.compile(r"\bmute\s+(the\s+)?(video|it|that|tab)\b"), "m", "mute"),
    (re.compile(r"\b(go\s+)?full ?screen\s*(it|the video)?\b"), "f", "fullscreen"),
]
# Do not fire the same thing twice because two chunks both caught the word.
REPEAT_GUARD_S = 3.0


def chrome_window(d) -> int | None:
    """The real Chrome window: the wide one, not a 10x10 or 200x200 decoy."""
    root = d.screen().root
    best = None
    for w in root.query_tree().children:
        try:
            cls = w.get_wm_class()
            if not cls or "chrome" not in " ".join(cls).lower():
                continue
            g = w.get_geometry()
            if g.width > 1000 and (best is None or g.width > best[1]):
                best = (w, g.width)
        except Exception:
            continue
    return best[0] if best else None


def focused_is_chrome(d) -> bool:
    try:
        w = d.get_input_focus().focus
        for _ in range(4):
            cls = w.get_wm_class()
            if cls and "chrome" in " ".join(cls).lower():
                return True
            parent = w.query_tree().parent
            if not parent:
                break
            w = parent
    except Exception:
        pass
    return False


def press(d, win, key: str) -> None:
    """Send one key to Chrome. Focus it first if it is not already focused."""
    if not focused_is_chrome(d):
        try:
            win.set_input_focus(X.RevertToParent, X.CurrentTime)
            d.sync()
            time.sleep(0.15)
        except Exception:
            pass
    code = d.keysym_to_keycode(XK.string_to_keysym(key))
    xtest.fake_input(d, X.KeyPress, code)
    d.sync()
    time.sleep(0.04)
    xtest.fake_input(d, X.KeyRelease, code)
    d.sync()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    heard = Path(sys.argv[1])

    d = display.Display()
    last: dict[str, float] = {}
    # Start at the end: do not replay everything said before this started.
    pos = heard.stat().st_size if heard.exists() else 0

    while True:
        try:
            size = heard.stat().st_size if heard.exists() else 0
            if size < pos:          # the mod truncates the file as it drains
                pos = 0
            if size > pos:
                with heard.open(errors="ignore") as fh:
                    fh.seek(pos)
                    chunk = fh.read()
                    pos = fh.tell()
                for line in chunk.splitlines():
                    text = line.split("\t")[-1].strip().lower()
                    if not text or len(text.split()) > MAX_WORDS:
                        continue
                    # Strip leading filler, then require the command to be the
                    # FIRST word. "pause" fires; "the word pause" does not.
                    stripped = text
                    while True:
                        nxt = LEAD.sub("", stripped, count=1)
                        if nxt == stripped:
                            break
                        stripped = nxt
                    head = re.sub(r"^[^a-z]+", "", stripped)
                    # Whisper rarely returns a clean one-word chunk: his
                    # "pause" arrives glued to neighbours, e.g. "saying pause.
                    # I have.". So allow the word ANYWHERE in a very short
                    # phrase, and only insist it leads a four-word one. Phrases
                    # that are plainly ABOUT the word are blocked outright.
                    if META.search(text):
                        continue
                    nwords = len(head.split())
                    hits: list[tuple[str, str]] = []
                    if nwords <= MAX_WORDS:
                        for pattern, key, label in COMMANDS:
                            m = pattern.search(head)
                            if m and not (nwords > 3 and m.start() != 0):
                                hits.append((key, label))
                                break
                    if not hits:
                        # An explicit imperative, at any sentence length.
                        for pattern, key, label in PHRASES:
                            if pattern.search(text):
                                hits.append((key, label))
                                break
                    for key, label in hits:
                        now = time.monotonic()
                        if now - last.get(label, -99) < REPEAT_GUARD_S:
                            break
                        win = chrome_window(d)
                        if win is None:
                            print("fastcmd: no Chrome window", flush=True)
                            break
                        press(d, win, key)
                        last[label] = now
                        print(f"fastcmd: {label} <- {text!r}", flush=True)
                        break
        except Exception as exc:                      # never die on one bad read
            print(f"fastcmd: {exc}", file=sys.stderr, flush=True)
        time.sleep(0.25)


if __name__ == "__main__":
    raise SystemExit(main())
