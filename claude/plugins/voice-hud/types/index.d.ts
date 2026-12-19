/** What Claude is doing right now, as the HUD shows it. */
export type Phase =
  | 'idle'
  | 'thinking'
  | 'speaking'
  | 'listening'
  | 'tool'

export type Activity = {
  phase: Phase
  /** Tool name while phase is 'tool'; otherwise a short label. */
  label: string
  /** Epoch ms the phase began, so the pane can show elapsed time. */
  since: number
}

/** Timing of the last spoken turn, pulled out of converse's own report. */
export type VoiceTurn = {
  /** Seconds the microphone was open. */
  record?: number
  /** Seconds Whisper took to transcribe. */
  stt?: number
  /** Seconds Kokoro's reply played. */
  play?: number
  /** Seconds to first audio. */
  ttfa?: number
  /** True when the turn came back with nothing heard. */
  noSpeech: boolean
  /** First words of what was heard, for confirmation at a glance. */
  heard: string
  at: number
}

export type LogLine = { text: string; at: number; kind: Phase }

/** Something the background listener caught while Claude was working. */
export type Interjection = {
  text: string
  at: number
  /** True once it has been handed to Claude as part of a converse result. */
  delivered: boolean
}

/** How hard this machine is working, for the panel. */
export type Machine = {
  ramUsedMb: number
  ramTotalMb: number
  /** Whole percent, 0-100, across all cores. */
  cpuPct: number
  /** Celsius, when the GPU can be read; otherwise undefined. */
  gpuC?: number
  gpuUsedMb?: number
  gpuTotalMb?: number
}

declare module 'claude-code' {
  interface PluginState {
    'voice-hud': {
      activity: Shaped<Activity>
      lastTurn: Shaped<VoiceTurn | null>
      log: Shaped<LogLine[]>
      turnCount: Shaped<number>
      caught: Shaped<Interjection[]>
      machine: Shaped<Machine | null>
    }
  }
}
