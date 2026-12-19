# voice-setup

A hands-free Claude Code setup for Linux: local speech in, local speech out,
and a terminal panel that shows what Claude is doing so you can work without
watching the screen.

Built and tested on Ubuntu with PipeWire, a Dell G5 5500 and a GTX 1660 Ti.
Nothing here needs sudo.

## What's in it

**Microphone noise suppression** (`pipewire/`) — WebRTC noise suppression via
`libpipewire-module-echo-cancel`, which PipeWire already ships. On a laptop
with audible fans this is not cosmetic: it is the difference between voice
turns that end when you stop talking and voice turns that run to their timeout
every single time. It cut the median noise frame by 62×. The whole
investigation, with the measurements, is in [docs/DIAGNOSIS.md](docs/DIAGNOSIS.md).

**The `voice-hud` mod** (`claude/plugins/voice-hud/`) — a Claude Code plugin
that draws a panel beside the transcript:

- one large word for what Claude is doing now — `LISTENING`, `SPEAKING`,
  `THINKING`, `WORKING`, `READY` — in a colour-matched box, mirrored into the
  spinner and the status line
- the previous turn's microphone, Whisper and playback seconds, plus the
  opening words of what Whisper heard, so you can see it understood you
- a second box for the background listener, below

**The background listener** (`claude/plugins/voice-hud/listener.sh`) — the
interesting part. You cannot interrupt Claude mid-sentence on this path
(see the barge-in note in [docs/DIAGNOSIS.md](docs/DIAGNOSIS.md)), so instead
this records while Claude is *working*, transcribes through your local Whisper,
and hands the text over at the next tool result. Talk during a long tool call
and it arrives in Claude's context a second or two later, with a chime so you
know it landed. The second panel box shows each line as `· caught`, then
`✓ in context` once Claude actually has it.

It only records while Claude is working, never while Claude is speaking or
listening, so it cannot transcribe Claude's own voice off the speakers and
cannot compete with `converse` for the same words.

**Barge-in** (`claude/plugins/voice-hud/bargein.py`) — start talking and Claude
stops, in about 200 ms. This is only possible because the microphone runs
through the echo canceller: with Claude's own voice subtracted, measured
leakage while the TTS plays at normal volume is a frame RMS of 0.00066 at its
loudest, *below* the silent room, against roughly 0.236 for speech. So
detecting an interruption needs nothing but a loudness test — no
transcription, no waiting on Whisper. It mutes only Claude's own audio stream,
matched by application name, so your music and your browser keep playing.

Firing also arms the background listener, because `converse` does not start
recording until its playback finishes — without that, the words you interrupt
with would go nowhere.

**A `tv` skill** (`claude/skills/tv/`) — the point of all of the above. Say
you want to watch something and Claude opens it in Chrome on the TV, reads the
titles back, plays what you name, puts it fullscreen, and then stops talking.
Barge-in means you can cut it off mid-sentence; the background listener means
it hears you during a page load.

**Desktop notification hooks** (`claude/settings-hooks.json`) — a loud popup
when Claude needs approval, a quiet one when it's your turn. No popup per
reply, since the reply is already spoken aloud.

## Install

```bash
git clone https://github.com/sudo-KNO3/voice-setup
cd voice-setup
./install.sh --dry-run   # see what it would touch
./install.sh
```

The `tv` skill goes in `~/.claude/skills/tv/`; `install.sh` does not place it
for you, since skills are personal. Copy it if you want it.

It detects your own microphone and output devices, backs up anything it would
overwrite, and refuses to guess about your settings file.

Then:

```bash
systemctl --user restart pipewire pipewire-pulse wireplumber
pactl set-default-source mic_ns
pactl set-source-volume mic_ns 55%       # lower if your mic clips

claude --plugin-dir ~/.claude/plugins/voice-hud
```

## Requirements

PipeWire (with `libpipewire-module-echo-cancel`), `pulseaudio-utils` for
`parecord`/`paplay`, `python3`, `curl`, `flock`, and `libnotify-bin` for the
popups. Plus [VoiceMode](https://github.com/mbailey/voicemode) with a local
Whisper server on `127.0.0.1:2022` and Kokoro on `127.0.0.1:8880`.

## Known rough edges

- The listener records in 4-second chunks, so a long sentence can be cut
  across two transcripts. Raising the chunk length fixes that but delays the
  chime.
- Whisper narrates silence as `(crickets chirping)`, `[BLANK_AUDIO]`, `*sighs*`
  and similar. These are filtered, but the filter is a list, not magic.
- Muting stops the *sound* immediately, but `converse` still plays out the
  rest of the message silently before it starts listening. A long spoken reply
  therefore leaves a long gap after an interruption. Keep replies short.
- The panel needs a wide terminal — it docks beside the transcript from about
  110 columns and waits below that.

## Licence

MIT, see [LICENSE](LICENSE).
