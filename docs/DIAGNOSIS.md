# Why voice felt slow, and what actually fixed it

Kept because the symptom points at the wrong cause, convincingly.

## The symptom

Every spoken turn felt like it had enormous latency. It was not the model
thinking and it was not the network.

## What the numbers said

Measured per turn, from `converse`'s own report:

| stage | time |
| --- | --- |
| speech → text (Whisper, local GPU) | 0.4–0.9 s |
| reply → first audio (Kokoro, local GPU) | 0.2–0.5 s |
| **microphone held open** | **120.2 s** |

The recording was running to the full `VOICEMODE_DEFAULT_LISTEN_DURATION`
ceiling on every turn. Nothing else was slow.

## The cause

Silence detection never fired, so the turn only ended when it hit the cap.

`webrtcvad` is not an energy gate — it is a speech classifier, and it reports
*speech* on broadband low-frequency noise. The room measured:

| | noise floor | speech |
| --- | --- | --- |
| overall | **-33.4 dBFS** | -18.2 dBFS |
| median 30 ms frame RMS | 0.01751 | — |
| loud frames (p90) | 0.02655 | 0.236 |

-33 dBFS is very loud for a "quiet" room; a quiet room is nearer -55 to -60.
The energy was concentrated at 120–300 Hz: laptop fan rumble. Every frame
looked like speech, so the silence timer stayed at zero.

The microphone was also clipping — peak 0.995 at 80 % input gain. Clipping
adds broadband harmonics, which makes the classifier worse.

## What did not work

- **Raising VAD aggressiveness.** It already defaults to `3`, the strictest
  setting. There was nothing above it to reach for.
- **Installing RNNoise.** Not in apt on Ubuntu here.

## What worked

PipeWire ships `libpipewire-module-echo-cancel`, and
`libwebrtc-audio-processing` was already installed — so WebRTC noise
suppression was available with no sudo and no packages at all. See
`pipewire/99-mic-noise-suppress.conf`.

| | before | after |
| --- | --- | --- |
| median frame RMS | 0.01751 | **0.00028** |
| p90 frame RMS | 0.02655 | **0.00039** |

A **62× drop** (-36 dB). Silence detection fired on the very next turn —
recording ended at 18.3 s against a 30 s cap, the first early cutoff of the
session.

Input gain was also dropped to 55 % to stop the clipping.

## Two traps worth remembering

**`sink_master` gets overridden.** Loading the module without pinning both
ends let WirePlumber re-link playback to the laptop speakers, and audio jumped
off the TV mid-conversation. Both ends are pinned with `target.object` in the
config for that reason.

**Barge-in is not available to `converse`.** `VOICEMODE_MOUTH_BARGE*` belongs
to VoiceMode's separate `mouth` subsystem (`python -m voice_mode.mouth`, its
own daemon). `tools/converse.py` never imports it, so those variables do
nothing for a Claude Code voice session however they are set. The background
listener in `claude/plugins/voice-hud/` solves the same problem a different
way: it records while Claude is working and hands the text over at the next
tool result.
