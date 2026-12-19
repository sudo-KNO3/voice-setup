#!/usr/bin/env python3
"""Stop Claude talking the moment Kiefer starts.

This is only possible because the microphone runs through PipeWire's WebRTC
echo canceller (see pipewire/99-mic-noise-suppress.conf). With Claude's own
voice subtracted from the microphone, measured leakage while the TTS plays at
normal volume on the TV is a frame RMS of 0.00066 at its very loudest -- below
the empty room. Speech measures around 0.236. That is ~350x of headroom, so
detecting an interruption needs nothing but a loudness test: no transcription,
no word matching, no waiting on Whisper.

When it fires it does two things:

  1. Mutes Claude's TTS stream, so Claude shuts up within ~200 ms.
  2. Flips the phase file to "thinking", which arms the background listener --
     otherwise the interruption would be spoken into nothing, because
     `converse` does not start recording until its playback finishes.

Run it for the session:  python3 bargein.py <phase-file>
"""
from __future__ import annotations

import fcntl
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import sounddevice as sd

# PortAudio does not know PipeWire node names, so take the system default
# input -- which the setup points at mic_ns. Override with $BARGEIN_DEVICE.
DEVICE = os.environ.get("BARGEIN_DEVICE") or None
RATE = 16000
BLOCK = 1600                  # 100 ms
# Echo leakage peaked at 0.00066; his speech sits near 0.236. Sit well clear
# of the first without demanding he shout.
THRESHOLD = 0.015
# 200 ms was too eager: he thinks out loud while Claude talks, so a stray
# word cut every sentence short and it looked like Claude had stopped
# responding entirely. Half a second of SUSTAINED speech means he means it.
HITS_TO_FIRE = 5              # 5 x 100 ms
# And ignore the opening of an utterance, so a trailing word from his last
# sentence cannot kill the reply before it starts.
GRACE_BLOCKS = 12             # 1.2 s
# Claude's TTS, as PipeWire names it. Deliberately specific: muting by sink
# alone would also silence Chrome and YouTube.
TTS_STREAM = re.compile(r"PipeWire ALSA \[python3\.\d+\]")


def pactl(*args: str) -> str:
    try:
        return subprocess.run(
            ["pactl", *args], capture_output=True, text=True, timeout=4
        ).stdout
    except Exception:
        return ""


def tts_sink_inputs() -> list[str]:
    """Sink-input ids that belong to Claude's voice, not to anything else."""
    out, current, found = pactl("list", "sink-inputs"), None, []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("Sink Input #"):
            current = line.split("#", 1)[1].strip()
        elif current and line.startswith("application.name") and TTS_STREAM.search(line):
            found.append(current)
            current = None
    return found


def set_muted(muted: bool) -> int:
    ids = tts_sink_inputs()
    for sid in ids:
        pactl("set-sink-input-mute", sid, "1" if muted else "0")
    return len(ids)


def phase_of(path: Path) -> str:
    try:
        return path.read_text(errors="ignore").strip()[:20]
    except Exception:
        return ""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    phase_file = Path(sys.argv[1])

    # Single instance. A mod reload spawns another copy, and two detectors
    # race each other muting and unmuting the same stream. The listener has
    # the same guard via flock(1); this is the python equivalent.
    # Wait for it rather than refusing: a mod reload kills the old child and
    # starts a new one, and failing fast lost that race, leaving no detector.
    lock_path = f"{phase_file}.bargein.lock"
    lock = open(lock_path, "w")
    deadline = time.monotonic() + 15
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.monotonic() > deadline:
                print(f"bargein: {lock_path} still held after 15s; exiting", file=sys.stderr)
                return 0
            time.sleep(0.3)

    hits = 0
    blocks = 0
    muted = False
    was_speaking = False

    def on_block(indata, _frames, _t, _status):
        nonlocal hits, blocks, muted, was_speaking
        phase = phase_of(phase_file)
        speaking = phase.startswith("speaking") or phase.startswith("listening")

        if not speaking:
            # Do NOT unmute here. Firing sets the phase to "thinking", so this
            # branch runs ~100 ms later -- unmuting here turned Claude straight
            # back on and the interruption did nothing.
            hits, was_speaking = 0, False
            return

        # A new utterance is starting: now it is safe to be audible again.
        # This is the only place that unmutes, and it must run: PipeWire's
        # stream-restore remembers a mute by application name and would apply
        # it to the next stream too.
        if not was_speaking:
            set_muted(False)
            muted = False
            hits, was_speaking = 0, True
            blocks = 0

        blocks += 1
        if blocks <= GRACE_BLOCKS:
            # PipeWire's module-stream-restore remembers a mute BY APPLICATION
            # NAME, so after this has fired a few times a brand new TTS stream
            # can be born already muted -- and the unmute at the start of the
            # phase ran before that stream existed, so it found nothing and did
            # nothing. Claude then "spoke" in silence. Retry while the stream
            # is appearing; a handful of pactl calls per utterance is cheap.
            if blocks in (2, 5, 9):
                set_muted(False)
            return

        if muted:
            return

        rms = float(np.sqrt(np.mean(np.square(indata[:, 0]))))
        hits = hits + 1 if rms > THRESHOLD else 0

        if hits >= HITS_TO_FIRE:
            # Only a real TTS stream means Claude is actually speaking. The
            # phase file says "listening" for the whole of a speak-then-listen
            # call, so it cannot tell playback from recording -- and firing
            # during the recording half muted nothing while flipping the phase,
            # which armed the background listener on top of converse and had
            # them both transcribing the same words.
            ids = tts_sink_inputs()
            if not ids:
                hits = 0
                return
            n = set_muted(True)
            muted = True
            hits = 0
            db = 20 * math.log10(max(rms, 1e-9))
            print(
                f"barge-in: {rms:.4f} ({db:.1f} dBFS) -> muted {n} stream(s)",
                flush=True,
            )
            # Arm the background listener, or the interruption is spoken into
            # nothing: converse does not record until its playback is done.
            try:
                phase_file.write_text("thinking")
            except Exception:
                pass

    try:
        with sd.InputStream(
            device=DEVICE, channels=1, samplerate=RATE,
            blocksize=BLOCK, dtype="float32", callback=on_block,
        ):
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        if muted:
            set_muted(False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
