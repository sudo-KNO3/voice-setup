#!/usr/bin/env python3
"""Listen continuously and transcribe whole utterances, not timed slices.

The first listener cut the microphone into fixed 2-second chunks. That
fragments sentences mid-thought -- "Think about how a microphone...", "comes
in and you're gonna", "So in that audio you have the" -- and Claude then has
to guess at half-sentences. Kiefer spotted it: "coming through in fragments,
that's a big thing, maybe that's the big problem."

So segment on silence instead. Thanks to the PipeWire echo canceller the
microphone hears neither Claude's voice nor the television, so a plain energy
gate is enough and is unambiguous: measured silence sits near 0.0003 and
speech near 0.03-0.24, roughly a hundredfold gap.

    listen_vad.py <out.tsv> [tee.tsv]

Writes "<epoch>\\t<text>" per utterance. The mod drains <out.tsv>; the tee is
a second copy nobody truncates, for fastcmd.py.
"""
from __future__ import annotations

import io
import os
import sys
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

RATE = 16000
BLOCK = 1600                     # 100 ms
# Silence measured ~0.0003, speech ~0.03-0.24. Sit an order of magnitude
# above the floor and well under the quietest speech from the couch.
START_RMS = 0.010
# Hysteresis: once talking, a lower bar keeps the utterance alive through
# the quiet parts of a sentence.
KEEP_RMS = 0.005
START_BLOCKS = 2                 # 200 ms of speech to open an utterance
HANG_BLOCKS = 9                  # 900 ms of quiet to close it
PREROLL_BLOCKS = 4               # 400 ms kept from before the trigger
MAX_SECONDS = 25                 # never hold the floor forever
MIN_SECONDS = 0.35               # a click is not an utterance

WHISPER = os.environ.get(
    "VOICEMODE_STT_URL", "http://127.0.0.1:2022/v1/audio/transcriptions"
)

NOISE = {
    "", "you", "thanks", "thank you", "bye", "oh", "uh", "um", "ah", "mm",
    "hmm", "mhm", "yeah", "okay", "ok", "so", "the", "a", "i",
}


def is_noise(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    # Whisper narrates silence as a stage direction.
    if (t[0], t[-1]) in {("(", ")"), ("[", "]"), ("*", "*")} or t.startswith("♪"):
        return True
    flat = "".join(c.lower() for c in t if c.isalnum() or c.isspace()).strip()
    return flat in NOISE or len(flat.replace(" ", "")) < 3


def transcribe(audio: np.ndarray) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    buf.seek(0)
    # curl rather than requests: VoiceMode's venv has numpy and sounddevice
    # but not requests, and this must run in that venv for the audio stack.
    import json as _json
    import subprocess
    import tempfile
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=True) as tmp:
            tmp.write(buf.read())
            tmp.flush()
            proc = subprocess.run(
                ["curl", "-s", "-m", "40", WHISPER,
                 "-F", f"file=@{tmp.name}", "-F", "model=whisper-1"],
                capture_output=True, text=True, timeout=45,
            )
        return (_json.loads(proc.stdout).get("text") or "").strip()
    except Exception as exc:
        print(f"listen_vad: whisper failed: {exc}", file=sys.stderr, flush=True)
        return ""


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    out = Path(sys.argv[1])
    tee = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    pre: list[np.ndarray] = []
    utt: list[np.ndarray] = []
    talking = False
    loud = 0
    quiet = 0

    def emit(audio: np.ndarray) -> None:
        if len(audio) / RATE < MIN_SECONDS:
            return
        text = transcribe(audio)
        if not text or is_noise(text):
            return
        line = f"{int(time.time())}\t{text}\n"
        with out.open("a") as fh:
            fh.write(line)
        if tee is not None:
            with tee.open("a") as fh:
                fh.write(line)
        print(f"listen_vad: {len(audio)/RATE:.1f}s -> {text}", flush=True)

    def on_block(indata, _frames, _t, _status):
        nonlocal talking, loud, quiet, pre, utt
        block = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(np.square(block))))

        if not talking:
            pre.append(block)
            del pre[:-PREROLL_BLOCKS]
            loud = loud + 1 if rms > START_RMS else 0
            if loud >= START_BLOCKS:
                talking, quiet = True, 0
                utt = list(pre)          # keep the run-up, so no clipped word
                pre = []
            return

        utt.append(block)
        quiet = 0 if rms > KEEP_RMS else quiet + 1
        over = len(utt) * BLOCK / RATE >= MAX_SECONDS
        if quiet >= HANG_BLOCKS or over:
            audio = np.concatenate(utt)
            talking, loud, utt = False, 0, []
            # Transcription is slow; do not block the audio callback.
            import threading
            threading.Thread(target=emit, args=(audio,), daemon=True).start()

    with sd.InputStream(
        channels=1, samplerate=RATE, blocksize=BLOCK,
        dtype="float32", callback=on_block,
    ):
        print("listen_vad: running", flush=True)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    raise SystemExit(main())
