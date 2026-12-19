#!/usr/bin/env bash
# Background listener: catches speech that happens while Claude is WORKING, so
# an interjection during a long tool call or a think is not lost.
#
# It runs for the whole session and gates itself on a phase file the voice-hud
# mod keeps up to date. It records only while the phase is "thinking" — never
# while Claude is speaking, so it cannot transcribe Claude's own voice coming
# back off the speakers, and never while converse is already listening, so the
# two do not compete for the same words.
#
#   usage: listener.sh <phase-file> <out-file> [device] [chunk_seconds]
set -uo pipefail

PHASE_FILE="${1:?usage: listener.sh <phase-file> <out-file> [device] [chunk]}"
OUT="${2:?usage: listener.sh <phase-file> <out-file> [device] [chunk]}"
DEVICE="${3:-mic_ns}"
# 2s, not 4: he measured the lag between speaking and Claude acting and
# wanted it down. Whisper on the GPU returns in ~0.5s, so the chunk length
# IS the latency. Shorter splits more sentences across chunks -- that is the
# trade, and he chose speed.
CHUNK="${4:-2}"
WHISPER="${VOICEMODE_STT_URL:-http://127.0.0.1:2022/v1/audio/transcriptions}"
CHIME="${VOICE_HUD_CHIME-/usr/share/sounds/freedesktop/stereo/message.oga}"

# Single instance. Two listeners would double every chime and log each
# interjection twice; a mod reload or a stale process made that easy to hit.
LOCK="${OUT}.lock"
exec 9>"$LOCK"
# Wait for the lock rather than refusing it. A mod reload kills the old child
# and starts a new one, and -n lost that race: the newcomer saw the dying
# copy's lock, exited, and the session was left with no listener at all.
if ! flock -w 15 9; then
  echo "voice-hud: another listener still holds $LOCK after 15s; exiting" >&2
  exit 0
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Whisper narrates silence rather than returning nothing.
is_noise() {
  local raw t
  raw="$(printf '%s' "$1" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  # A stage direction: (crickets chirping), [BLANK_AUDIO], *sighs*, ♪.
  case "$raw" in
    \(*\)|\[*\]|\**\*|'♪'*|*'♪') return 0 ;;
  esac
  t="$(printf '%s' "$raw" | tr '[:upper:]' '[:lower:]' | tr -d '[:space:][:punct:]')"
  [[ -z "$t" ]] && return 0
  case "$t" in
    blankaudio|silence|inaudible|music|applause|thanks|thankyou|you|bye|oh|uh|um|ah|hmm|mm) return 0 ;;
  esac
  # Two or three stray characters are noise, not a sentence.
  (( ${#t} < 4 )) && return 0
  return 1
}

# Record whenever Claude is working and NOT using the microphone itself:
# "thinking" (between steps) and "tool" (a tool call, often the longest wait,
# and the one he most wants to talk through). Never "speaking" or "listening".
# Record whenever Claude is NOT using the microphone itself.
#
# That means "thinking" and "tool" (the long waits), and also while Claude is
# SPEAKING -- which was a dead zone: converse does not start recording until
# its playback finishes, and the phase reads "listening" for the whole call,
# so anything said over Claude was lost outright. He asked twice to pause a
# video and neither request reached anyone.
#
# Claude speaking is detected by its TTS stream existing, not by the phase,
# because the phase cannot tell playback from recording. The echo canceller
# means the mic does not hear that TTS anyway.
# Always on.
#
# It used to be gated on the phase, which left two holes he kept falling
# into: speech over Claude's TTS was lost, and speech during a converse
# listening window never reached fastcmd (converse holds that audio until
# its window closes, which can be a minute). The echo canceller means this
# never hears Claude or the television, so there is nothing to gate against;
# two recorders on the same source is fine. The cost is that a sentence said
# during a converse window arrives twice, once from each path.
working() { return 0; }

while true; do
  if ! working; then
    sleep 0.4
    continue
  fi

  CLIP="$WORK/clip.wav"
  rm -f "$CLIP"
  timeout "$((CHUNK + 2))" parecord --device="$DEVICE" --rate=16000 --channels=1 \
    --file-format=wav "$CLIP" &
  REC=$!

  # Stop early if Claude starts speaking or listening mid-chunk.
  for _ in $(seq 1 $((CHUNK * 5))); do
    working || break
    sleep 0.2
  done
  kill "$REC" 2>/dev/null
  wait "$REC" 2>/dev/null

  [[ -s "$CLIP" ]] || continue

  TEXT="$(curl -s -m 20 "$WHISPER" -F "file=@$CLIP" -F model=whisper-1 2>/dev/null \
          | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("text","").strip())
except Exception: print("")' 2>/dev/null)"

  if [[ -n "$TEXT" ]] && ! is_noise "$TEXT"; then
    printf '%s\t%s\n' "$(date +%s)" "$TEXT" >> "$OUT"
    # A second copy nobody truncates. The mod drains $OUT every 1.2s, so a
    # tailer racing it would miss lines; fastcmd.py reads this instead.
    [[ -n "${VOICE_HUD_TEE:-}" ]] && printf '%s\t%s\n' "$(date +%s)" "$TEXT" >> "$VOICE_HUD_TEE"
    # Audible receipt: he asked for "feedback that it's actually been taking
    # in", and he is usually not looking at the screen. Quiet and short, so it
    # does not land in the next chunk as speech.
    [[ -n "$CHIME" && -r "$CHIME" ]] && paplay --volume=26000 "$CHIME" 2>/dev/null &
  fi
done
