#!/usr/bin/env bash
# Find a python that has sounddevice and numpy, then run bargein.py with it.
#
# The mod calls this rather than a python path directly, so the setup moves
# between machines. VoiceMode's own venv is tried first because it is
# guaranteed to have both; override with $VOICE_HUD_PYTHON.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PHASE_FILE="${1:?usage: bargein.sh <phase-file>}"

has_deps() {
  [[ -x "$1" ]] && "$1" -c 'import sounddevice, numpy' >/dev/null 2>&1
}

CANDIDATES=(
  "${VOICE_HUD_PYTHON:-}"
  "$HOME/.local/share/uv/tools/voice-mode/bin/python"
  "$HOME/.voicemode/venv/bin/python"
  "$(command -v python3 || true)"
)

for PY in "${CANDIDATES[@]}"; do
  [[ -n "$PY" ]] || continue
  if has_deps "$PY"; then
    exec "$PY" "$HERE/bargein.py" "$PHASE_FILE"
  fi
done

echo "voice-hud: no python with sounddevice and numpy found; barge-in disabled." >&2
echo "voice-hud: set VOICE_HUD_PYTHON to one that has them." >&2
exit 0
