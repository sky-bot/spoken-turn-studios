import { useEffect, useRef, useState, type RefObject } from 'react'
import { replayWav, speechRate, type PcmStream } from './pcmSpeech'
import { playbackTimestamp } from './bookingLatency'

export function useReadbackAutoplay(
  audioContext: RefObject<AudioContext | null>,
  base64: string | undefined,
  turnId: string | undefined,
  measureLatency = false,
  pcm?: PcmStream,
  enabled = true,
) {
  const [playing, setPlaying] = useState(false)
  const [settledTurnId, setSettledTurnId] = useState<string>()
  const [playback, setPlayback] = useState<{ turnId: string; onsetAt: number; clock: 'output' | 'estimated' }>()
  const settled = useRef<string | undefined>(undefined)
  const cancel = useRef<(() => void) | null>(null)

  const [replay, setReplay] = useState<{ id: string; url: string }>()
  const queue = useRef<{ sources: Set<AudioBufferSourceNode>; index: number; next: number; done: boolean } | null>(null)
  const streaming = enabled && Boolean(pcm)

  useEffect(() => {
    if (!pcm?.done || !turnId) return
    const url = URL.createObjectURL(replayWav(pcm.chunks))
    setReplay({ id: turnId, url })
    return () => URL.revokeObjectURL(url)
  }, [pcm, turnId])

  function markSettled(id: string | undefined) {
    settled.current = id
    setSettledTurnId(id)
  }

  useEffect(() => {
    if (!streaming || !turnId) return
    const sources = new Set<AudioBufferSourceNode>()
    queue.current = { sources, index: 0, next: 0, done: false }
    function stop() {
      queue.current = null
      for (const source of sources) {
        source.onended = null
        if (source.buffer) source.stop()
        source.disconnect()
      }
      sources.clear()
      setPlaying(false)
    }
    cancel.current = stop
    return () => {
      stop()
      cancel.current = null
    }
  }, [streaming, turnId])

  useEffect(() => {
    const current = queue.current
    if (!pcm || !current || !turnId || settled.current === turnId) return
    const context = audioContext.current
    const finish = () => {
      if (current.done && !current.sources.size) {
        setPlaying(false)
        markSettled(turnId)
      }
    }
    try {
      if (context?.state !== 'running') throw new Error('Audio unavailable')
      while (current.index < pcm.chunks.length) {
        const bytes = pcm.chunks[current.index]
        const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
        const buffer = context.createBuffer(1, bytes.length / 2, speechRate)
        const channel = buffer.getChannelData(0)
        for (let i = 0; i < channel.length; i++) channel[i] = view.getInt16(i * 2, true) / 32768
        const source = context.createBufferSource()
        source.buffer = buffer
        source.connect(context.destination)
        current.sources.add(source)
        source.onended = () => {
          source.disconnect()
          current.sources.delete(source)
          finish()
        }
        const start = Math.max(context.currentTime, current.next)
        source.start(start)
        if (current.index === 0 && measureLatency) {
          setPlayback({ turnId, ...playbackTimestamp(context, start, performance.now()) })
        }
        current.next = start + buffer.duration
        current.index++
        setPlaying(true)
      }
      current.done = pcm.done
      finish()
    } catch {
      cancel.current?.()
      markSettled(turnId)
    }
  }, [audioContext, measureLatency, pcm, streaming, turnId])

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
    replayUrl: pcm?.done && replay && replay.id === turnId ? replay.url : undefined,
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
