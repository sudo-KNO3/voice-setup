import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Activity, Interjection, LogLine, Phase, VoiceTurn } from '../types'

const PANE = 'voice-hud'

/** Where the background listener and the mod meet. */
const PHASE_FILE = '/tmp/claude-1000/voice-hud-phase'
const HEARD_FILE = '/tmp/claude-1000/voice-hud-heard.tsv'

/** The voicemode converse tool, whichever prefix the plugin loads under. */
const isConverse = (tool: string) => /voicemode.*converse$/.test(tool)

const activity = atom(
  { plugin: 'voice-hud', key: 'activity' } as const,
  { phase: 'idle', label: 'ready', since: Date.now() } as Activity,
  { shape: 'activity-1' },
)

const lastTurn = atom(
  { plugin: 'voice-hud', key: 'lastTurn' } as const,
  null as VoiceTurn | null,
  { shape: 'turn-1' },
)

const log = atom({ plugin: 'voice-hud', key: 'log' } as const, [] as LogLine[], {
  shape: 'log-1',
})

const turnCount = atom(
  { plugin: 'voice-hud', key: 'turnCount' } as const,
  0,
  { shape: 'count-1' },
)

const caught = atom(
  { plugin: 'voice-hud', key: 'caught' } as const,
  [] as Interjection[],
  { shape: 'caught-2' },
)

/** Pull `ttfa 0.4s, play 11.4s, record 18.3s, stt 0.6s` out of converse's report. */
const num = (text: string, key: string) => {
  const hit = new RegExp(`${key}\\s+([0-9.]+)s`).exec(text)

  return hit ? Number(hit[1]) : undefined
}

const heardFrom = (text: string) => {
  const hit = /Voice response:\s*([\s\S]*?)(?:\(STT:|\| Timing:|$)/.exec(text)

  return (hit?.[1] ?? '').replace(/\s+/g, ' ').trim()
}

const COLOR: Record<Phase, string> = {
  idle: 'gray',
  thinking: 'cyan',
  speaking: 'magenta',
  listening: 'green',
  tool: 'yellow',
}

/**
 * The listener only records while this says `thinking`, so it never picks up
 * Claude's own voice and never competes with converse for the same words.
 */
const setPhaseFile = async ($: any, phase: Phase) => {
  try {
    await $.fs.write(PHASE_FILE, phase)
  } catch {
    /* the HUD works without the background listener */
  }
}

/**
 * The one reader of the listener's file. A timer calls this so a capture shows
 * in the pane the moment it happens, rather than only when Claude next speaks.
 */
const drainFile = async ($: any): Promise<number> => {
  try {
    const raw = String(await $.fs.read(HEARD_FILE))
    const lines = raw
      .split('\n')
      .map(line => line.split('\t')[1] ?? '')
      .map(text => text.trim())
      .filter(text => text !== '')
    if (lines.length === 0) return 0
    await $.fs.write(HEARD_FILE, '')
    await update($, caught, list =>
      [...list, ...lines.map(text => ({ text, at: Date.now(), delivered: false }))].slice(-40),
    )

    return lines.length
  } catch {
    return 0
  }
}

const HEAD: Record<Phase, string> = {
  idle: 'READY',
  thinking: 'THINKING',
  speaking: 'SPEAKING',
  listening: 'LISTENING',
  tool: 'WORKING',
}


export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'voice-hud',
      description: 'Open the voice HUD pane',
    })
    void $.ui.open({ id: PANE, title: 'Voice' })
    await update($, activity, () => ({
      phase: 'idle' as const,
      label: 'ready',
      since: Date.now(),
    }))

    const started = await next(e)

    // One listener for the session; it gates itself on the phase file.
    try {
      await $.fs.write(HEARD_FILE, '')
      await setPhaseFile($, 'idle')
      void (async () => {
        const listener = $.process.spawn({
          argv: ['bash', `${$.plugin.root}/listener.sh`, PHASE_FILE, HEARD_FILE],
        })
        for await (const { text } of listener) $.ui.log(text, { to: 'debug' })
      })()
      // Barge-in: mutes Claude's TTS when he starts talking over it. Only
      // viable because the mic runs through the echo canceller -- see
      // bargein.py. Needs a python with sounddevice and numpy.
      void (async () => {
        const guard = $.process.spawn({
          argv: ['bash', `${$.plugin.root}/bargein.sh`, PHASE_FILE],
        })
        for await (const { text } of guard) $.ui.log(text, { to: 'debug' })
      })()
      // Show a capture as it lands, not only when Claude next speaks.
      $.clock.every(1200, () => void drainFile($))
    } catch {
      /* no background listening; the HUD still works */
    }

    return started
  })

  on('command.run', { command: 'voice-hud' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Voice' })

    return { text: 'Voice HUD opened.' }
  })

  on('tool.call', async ($, e, next) => {
    const voice = isConverse(e.tool)
    // MCP arguments are not in the built-in tool table, so read them loosely.
    const args = e as unknown as Record<string, unknown>
    // converse with wait_for_response false only speaks; otherwise it listens too.
    const listens = args.wait_for_response !== false && args.turns === undefined
    const phase: Phase = voice ? (listens ? 'listening' : 'speaking') : 'tool'
    const label = voice ? (listens ? 'speak, then listen' : 'speaking') : e.tool

    // Nothing the HUD does may stop a tool from running.
    const note = async (fn: () => Promise<void>) => {
      try {
        await fn()
      } catch {
        /* a HUD that cannot draw must still let the work through */
      }
    }

    await note(async () => {
      await update($, activity, () => ({ phase, label, since: Date.now() }))
      $.ui.status(`${HEAD[phase]} · ${label}`)
      await setPhaseFile($, phase)
    })

    const ran = await next(e)

    await note(async () => {
      if (voice) {
        const text = JSON.stringify(ran?.result ?? '')
        const turn: VoiceTurn = {
          ttfa: num(text, 'ttfa'),
          play: num(text, 'play'),
          record: num(text, 'record'),
          stt: num(text, 'stt'),
          noSpeech: /No speech detected/.test(text),
          heard: heardFrom(text),
          at: Date.now(),
        }
        await update($, lastTurn, () => turn)
        await update($, turnCount, n => n + 1)
        await update($, log, list =>
          [
            ...list,
            {
              text: turn.noSpeech
                ? 'nothing heard'
                : `heard ${turn.record ?? '?'}s: ${turn.heard.slice(0, 60)}`,
              at: Date.now(),
              kind: 'listening' as const,
            },
          ].slice(-40),
        )
        if (turn.noSpeech) $.ui.toast('Nothing heard — say it again')
      } else {
        await update($, log, list =>
          [...list, { text: e.tool, at: Date.now(), kind: 'tool' as const }].slice(-40),
        )
      }

      await update($, activity, () => ({
        phase: 'thinking' as const,
        label: 'working',
        since: Date.now(),
      }))
      $.ui.status('THINKING')
      await setPhaseFile($, 'thinking')
    })

    // Hand Claude anything said while it was working, at the FIRST tool result
    // after it was said rather than waiting for the next spoken turn -- waiting
    // let interjections pile up, and the pane read "7 waiting to hand over".
    if (ran?.result !== undefined && ran.deny === undefined) {
      await drainFile($).catch(() => 0)
      const pending = (await read($, caught).catch(() => [] as Interjection[])).filter(
        one => !one.delivered,
      )

      if (pending.length > 0) {
        const said = pending.map(one => `"${one.text}"`).join(' ')
        const banner =
          `\n\n[voice-hud] Said aloud while you were working, caught by the ` +
          `background listener (transcription may be imperfect): ${said}`

        // Only touch a result whose shape makes this safe: a plain string, or
        // a record with string stdout. Anything else keeps its own schema.
        let carried: typeof ran | undefined
        if (typeof ran.result === 'string') {
          carried = { ...ran, result: `${ran.result}${banner}` }
        } else if (
          ran.result !== null &&
          typeof ran.result === 'object' &&
          typeof (ran.result as { stdout?: unknown }).stdout === 'string'
        ) {
          const record = ran.result as { stdout: string }
          carried = { ...ran, result: { ...record, stdout: `${record.stdout}${banner}` } }
        }

        if (carried !== undefined) {
          await note(async () => {
            await update($, caught, list =>
              list.map(one => (one.delivered ? one : { ...one, delivered: true })),
            )
          })

          return carried
        }
      }
    }

    return ran
  })

  on('turn.complete', async ($, e, next) => {
    await update($, activity, () => ({
      phase: 'idle' as const,
      label: 'your turn',
      since: Date.now(),
    }))
    $.ui.status('READY · your turn')
    await setPhaseFile($, 'idle')

    return next(e)
  })

  // Put the live phase in the spinner, so it reads without the pane.
  on('ui.render', { component: 'Spinner' }, async ($, e, next) => {
    const now = await read($, activity)
    if (now.phase === 'idle') return next(e)
    const { Text } = $.ui.resolve(e)

    return (
      <Text color={COLOR[now.phase]} bold>
        {HEAD[now.phase]} {now.phase === 'tool' ? now.label : ''}
      </Text>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const now = await read($, activity)
    const turn = await read($, lastTurn)
    const mine = await read($, caught)
    const pending = mine.filter(one => !one.delivered)
    // The ear records through tool calls too, not just the gaps between them.
    const armed = now.phase === 'thinking' || now.phase === 'tool'

    return (
      <Box flexDirection="column" gap={1}>
        <Box
          borderStyle="round"
          borderColor={COLOR[now.phase]}
          paddingX={1}
          flexDirection="column"
        >
          <Text color={COLOR[now.phase]} bold>
            {HEAD[now.phase]}
          </Text>
          <Text dimColor>{now.label}</Text>
        </Box>

        <Box
          borderStyle="round"
          borderColor={armed ? 'green' : 'gray'}
          paddingX={1}
          flexDirection="column"
        >
          <Text color={armed ? 'green' : 'gray'} bold>
            {armed ? '● ALSO LISTENING' : '○ ear on standby'}
          </Text>
          <Text dimColor>
            {armed ? 'talk now — it records while I work' : 'arms when I start working'}
          </Text>
          {mine.slice(-4).map(one => (
            <Text color={one.delivered ? 'green' : 'yellow'}>
              {one.delivered ? '✓ in context' : '· caught'} {one.text.slice(0, 44)}
            </Text>
          ))}
          {mine.length === 0 && <Text dimColor>nothing caught yet</Text>}
        </Box>

        {turn && (
          <Box flexDirection="column">
            <Text bold dimColor>
              LAST TURN
            </Text>
            {turn.noSpeech ? (
              <Text color="red">nothing heard</Text>
            ) : (
              <Text>
                mic {turn.record ?? '?'}s · whisper {turn.stt ?? '?'}s · reply{' '}
                {turn.play ?? '?'}s
              </Text>
            )}
            {turn.heard !== '' && <Text dimColor>“{turn.heard.slice(0, 120)}”</Text>}
          </Box>
        )}

      </Box>
    )
  })
}
