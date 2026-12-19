#!/usr/bin/env bash
# Install this voice setup on a Linux machine with PipeWire.
#
# Everything it does is reversible and nothing needs sudo. It backs up any file
# it would overwrite, and it detects your audio devices rather than assuming
# the ones this was built on.
#
#   ./install.sh            # install
#   ./install.sh --dry-run  # print what it would do
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY=0
[[ "${1:-}" == "--dry-run" ]] && DRY=1

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33m !\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31m x\033[0m %s\n' "$*" >&2; exit 1; }
run()  { if (( DRY )); then printf '    would: %s\n' "$*"; else eval "$@"; fi; }

backup() {
  local f="$1"
  [[ -e "$f" ]] || return 0
  run "cp -n '$f' '$f.bak-$(date +%Y%m%d%H%M%S)'"
  say "backed up $f"
}

# ---------------------------------------------------------------- checks ----
command -v pactl   >/dev/null || die "pactl not found; this needs PipeWire or PulseAudio."
command -v python3 >/dev/null || die "python3 not found."
command -v curl    >/dev/null || die "curl not found."
command -v parecord >/dev/null || die "parecord not found (package: pulseaudio-utils)."
command -v flock   >/dev/null || warn "flock not found; the listener's single-instance guard will not work."
command -v notify-send >/dev/null || warn "notify-send not found; desktop popups will not appear (package: libnotify-bin)."

PW_MODULE_DIR="$(ls -d /usr/lib/*/pipewire-0.3 2>/dev/null | head -1 || true)"
if [[ -z "$PW_MODULE_DIR" || ! -e "$PW_MODULE_DIR/libpipewire-module-echo-cancel.so" ]]; then
  warn "libpipewire-module-echo-cancel.so not found. Noise suppression will not load."
  warn "On Debian/Ubuntu it ships with pipewire itself; check your pipewire version."
fi

# ------------------------------------------------------- detect devices ----
# The config pins both ends so WirePlumber cannot re-link playback somewhere
# unexpected, so it needs this machine's real device names.
MIC="$(pactl get-default-source 2>/dev/null || true)"
SINK="$(pactl get-default-sink 2>/dev/null || true)"

# If a previous run is already active the "default" source IS the virtual one,
# and nothing records which real device it was built on -- so guess, and say so.
# Override either with: MIC=<name> SINK=<name> ./install.sh
MIC="${MIC_OVERRIDE:-$MIC}"
if [[ "$MIC" == mic_ns || -z "$MIC" ]]; then
  REAL="$(pactl list sources short 2>/dev/null \
          | awk '$2 !~ /\.monitor$/ && $2 != "mic_ns" {print $2}')"
  # Prefer a built-in microphone over a headset jack, which is usually empty.
  MIC="$(printf '%s\n' "$REAL" | grep -iE 'mic' | head -1 || true)"
  [[ -n "$MIC" ]] || MIC="$(printf '%s\n' "$REAL" | head -1)"
  warn "default source is the virtual one; guessed the real microphone."
  warn "if that is wrong, re-run as:  MIC_OVERRIDE=<name> ./install.sh"
  warn "candidates:"
  printf '%s\n' "$REAL" | sed 's/^/      /' >&2
fi
SINK="${SINK_OVERRIDE:-$SINK}"
[[ -n "$MIC"  ]] || die "could not find a microphone. Run: pactl list sources short"
[[ -n "$SINK" ]] || die "could not find an output. Run: pactl list sinks short"

say "microphone: $MIC"
say "output:     $SINK"

# ----------------------------------------------- 1. noise suppression ----
PW_DIR="$HOME/.config/pipewire/pipewire.conf.d"
PW_CONF="$PW_DIR/99-mic-noise-suppress.conf"
say "writing $PW_CONF"
backup "$PW_CONF"
run "mkdir -p '$PW_DIR'"
if (( DRY )); then
  printf '    would: render 99-mic-noise-suppress.conf with the devices above\n'
else
  sed -e "s|@MIC@|$MIC|" -e "s|@SINK@|$SINK|" \
      "$HERE/pipewire/99-mic-noise-suppress.conf" > "$PW_CONF"
fi

# ------------------------------------------------------- 2. the mod ----
MOD_DST="$HOME/.claude/plugins/voice-hud"
say "installing the voice-hud mod to $MOD_DST"
run "mkdir -p '$MOD_DST'"
run "cp -r '$HERE/claude/plugins/voice-hud/.' '$MOD_DST/'"
run "chmod +x '$MOD_DST/listener.sh'"

# ------------------------------------------------- 3. voicemode.env ----
VM_ENV="$HOME/.voicemode/voicemode.env"
if [[ -f "$VM_ENV" ]]; then
  if grep -q "VOICEMODE_DEFAULT_LISTEN_DURATION" "$VM_ENV" 2>/dev/null; then
    say "voicemode.env already sets a listen duration; leaving it alone"
  else
    backup "$VM_ENV"
    say "appending settings to $VM_ENV"
    run "cat '$HERE/voicemode/voicemode.env.example' >> '$VM_ENV'"
  fi
else
  warn "no $VM_ENV -- install VoiceMode first, then re-run this."
fi

# --------------------------------------------------------- 4. hooks ----
say "desktop notification hooks are NOT merged automatically."
say "  Settings files are easy to corrupt; merge the \"hooks\" key from"
say "  claude/settings-hooks.json into ~/.claude/settings.json yourself."

# --------------------------------------------------------- finish ----
cat <<EOF

$(say "done")

Restart PipeWire so noise suppression loads:

    systemctl --user restart pipewire pipewire-pulse wireplumber

Then point your microphone at the filtered source:

    pactl set-default-source mic_ns
    pactl set-source-volume mic_ns 55%     # lower if your mic clips

Start Claude Code with the mod:

    claude --plugin-dir $MOD_DST

Check it worked -- the noise floor should fall a long way:

    docs/DIAGNOSIS.md explains the numbers to expect.
EOF
