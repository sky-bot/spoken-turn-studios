import { useEffect, useRef, useState, type RefObject } from 'react'
import { playbackTimestamp } from './bookingLatency'

const reserveSeconds = 0.16
const schedulingHeadroomSeconds = 0.16
const finalHeadroomSeconds = 0.04

type Stream = {
  turnId: string
  count: number
  nextAt: number
  sources: AudioBufferSourceNode[]
  stopped: boolean
  started: boolean
  buffered: AudioBuffer[]
  bufferedSeconds: number
  rebuffering: boolean
  finishTimer?: number
}

export function useStreamedSpeech(contextRef: RefObject<AudioContext | null>, turnId: string | undefined,
  chunks: string[] | undefined, complete: boolean, enabled: boolean, measureLatency: boolean, after = 0) {
  const stream = useRef<Stream | null>(null)
  const [playing, setPlaying] = useState(false)
  const [settledTurnId, setSettledTurnId] = useState<string>()
  const [playback, setPlayback] = useState<{ turnId: string; onsetAt: number; clock: 'output' | 'estimated' }>()

  useEffect(() => {
    const context = contextRef.current
    if (!context || !turnId || !enabled || !chunks?.length || settledTurnId === turnId || context.state !== 'running') return
    if (stream.current?.turnId !== turnId) {
      const old = stream.current
      if (old) {
        old.stopped = true
        if (old.finishTimer) window.clearTimeout(old.finishTimer)
        for (const source of old.sources) { try { source.stop() } catch { /* already finished */ } }
      }
      stream.current = {
        turnId, count: 0, nextAt: context.currentTime, sources: [], stopped: false,
        started: false, buffered: [], bufferedSeconds: 0, rebuffering: true,
      }
    }
    const current = stream.current
    for (const encoded of chunks.slice(current.count)) {
      const binary = atob(encoded)
      const sampleCount = Math.floor(binary.length / 2)
      if (!sampleCount) continue
      const buffer = context.createBuffer(1, sampleCount, 24000)
      const output = buffer.getChannelData(0)
      const bytes = new DataView(new ArrayBuffer(sampleCount * 2))
      for (let index = 0; index < sampleCount * 2; index++) bytes.setUint8(index, binary.charCodeAt(index))
      for (let index = 0; index < sampleCount; index++) output[index] = bytes.getInt16(index * 2, true) / 32768
      current.buffered.push(buffer)
      current.bufferedSeconds += buffer.duration
    }
    current.count = chunks.length
    if (current.stopped) return
    // Build a small reserve before starting or recovering from starvation.
    // Once playing, schedule contiguous chunks using the existing audio clock.
    if (current.started && current.nextAt <= context.currentTime) current.rebuffering = true
    if (current.rebuffering && !complete && current.bufferedSeconds < reserveSeconds - 1e-6) return
    if (current.buffered.length) {
      if (current.rebuffering) {
        // Deepgram can deliver an initial 160 ms burst followed by a network
        // pause. Keep scheduling headroom as well as decoded audio in reserve.
        const leadSeconds = complete ? finalHeadroomSeconds : schedulingHeadroomSeconds
        current.nextAt = Math.max(context.currentTime + leadSeconds, after)
      }
      current.rebuffering = false
      for (const buffer of current.buffered) {
        const source = context.createBufferSource()
        source.buffer = buffer
        source.connect(context.destination)
        const startAt = Math.max(current.nextAt, after)
        source.start(startAt)
        current.nextAt = startAt + buffer.duration
        current.sources.push(source)
        source.onended = () => { source.disconnect(); current.sources = current.sources.filter((item) => item !== source) }
        if (!current.started) {
          current.started = true
          setPlaying(true)
          if (measureLatency) setPlayback({ turnId, ...playbackTimestamp(context, startAt, performance.now()) })
        }
      }
      current.buffered = []
      current.bufferedSeconds = 0
    }
    if (complete && !current.finishTimer) {
      current.finishTimer = window.setTimeout(() => {
        if (!current.stopped) { setPlaying(false); setSettledTurnId(turnId) }
      }, Math.max(0, (current.nextAt - context.currentTime) * 1000 + 40))
    }
  }, [contextRef, turnId, chunks, complete, enabled, measureLatency, settledTurnId, after])

  useEffect(() => () => {
    const current = stream.current
    if (!current) return
    current.stopped = true
    if (current.finishTimer) window.clearTimeout(current.finishTimer)
    for (const source of current.sources) { try { source.stop() } catch { /* already finished */ } }
    stream.current = null
  }, [])

  return {
    playing, playback, settledTurnId, endsAt: stream.current?.nextAt ?? 0,
    stop: () => {
      const current = stream.current
      if (!current) return
      current.stopped = true
      current.buffered = []
      current.bufferedSeconds = 0
      if (current.finishTimer) window.clearTimeout(current.finishTimer)
      for (const source of current.sources) { try { source.stop() } catch { /* already finished */ } }
      setPlaying(false)
      setSettledTurnId(current.turnId)
    },
  }
}
