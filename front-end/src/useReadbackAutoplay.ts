import { useEffect, useRef, useState, type RefObject } from 'react'
import { playbackTimestamp } from './bookingLatency'

export function useReadbackAutoplay(
  audioContext: RefObject<AudioContext | null>,
  base64: string | undefined,
  turnId: string | undefined,
  measureLatency = false,
) {
  const [playing, setPlaying] = useState(false)
  const [settledTurnId, setSettledTurnId] = useState<string>()
  const [playback, setPlayback] = useState<{ turnId: string; onsetAt: number; clock: 'output' | 'estimated' }>()
  const settled = useRef<string | undefined>(undefined)
  const cancel = useRef<(() => void) | null>(null)

  function markSettled(id: string | undefined) {
    settled.current = id
    setSettledTurnId(id)
  }

  useEffect(() => {
    const context = audioContext.current
    if (!base64 || !turnId || settled.current === turnId) return
    if (context?.state !== 'running') {
      markSettled(turnId)
      return
    }

    let cancelled = false
    let source: AudioBufferSourceNode | undefined
    function stop() {
      cancelled = true
      if (source) {
        source.onended = null
        source.stop()
        source.disconnect()
        source = undefined
      }
      setPlaying(false)
    }
    cancel.current = stop

    async function play(context: AudioContext, clip: string) {
      try {
        const bytes = Uint8Array.from(atob(clip), (character) => character.charCodeAt(0))
        const decoded = await context.decodeAudioData(bytes.buffer)
        if (cancelled) return
        if (context.state !== 'running') {
          markSettled(turnId)
          return
        }
        source = context.createBufferSource()
        source.buffer = decoded
        source.connect(context.destination)
        source.onended = () => {
          source?.disconnect()
          source = undefined
          setPlaying(false)
          markSettled(turnId)
        }
        const contextStart = context.currentTime
        source.start()
        if (measureLatency && turnId) {
          setPlayback({ turnId, ...playbackTimestamp(context, contextStart, performance.now()) })
        }
        setPlaying(true)
      } catch {
        source?.disconnect()
        source = undefined
        if (!cancelled) markSettled(turnId)
      }
    }

    void play(context, base64)
    return () => {
      stop()
      cancel.current = null
    }
  }, [audioContext, base64, turnId, measureLatency])

  return {
    playing,
    playback,
    settledTurnId,
    stop: () => {
      if (!cancel.current) return
      cancel.current()
      markSettled(turnId)
    },
  }
}
