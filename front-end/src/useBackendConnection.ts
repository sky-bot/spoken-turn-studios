import { useCallback, useEffect, useRef, useState } from 'react'
import { isBookingDemoDisconnect } from './bookingDisconnect'
import { readBookingDraft, type BookingDraft } from './bookingDraft'
import { decodePcm, type PcmStream } from './pcmSpeech'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'

type BookingResponse = {
  version: number
  turnId: string
  text: string
  kind: 'booking_question' | 'booking_readback' | 'booking_confirmation' | 'booking_response' | 'booking_retry'
  status?: 'confirmed' | 'declined'
  reservationId?: string
  restored?: boolean
  audioPending?: boolean
  extractionMs?: number
  reservationWriteMs?: number
  firstAudioMs?: number
  pcm?: PcmStream
  synthesisMs?: number
  audioReceivedAt?: number
  audio?: { phase: 'ready'; base64: string } | { phase: 'error' }
}

export type BookingTraceEvent = { at: string; event: string; attempt_id: string; reservation_id?: string }

function duration(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : undefined
}

export function useBackendConnection(enabled: boolean, measureLatency = false) {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
  const [response, setResponse] = useState<BookingResponse | null>(null)
  const [attempt, setAttempt] = useState(0)
  const currentSocket = useRef<WebSocket | null>(null)
  const callId = useRef('')
  const [restoredDraft, setRestoredDraft] = useState<BookingDraft | null>(null)
  const [resumed, setResumed] = useState(false)
  const [bookingInterrupted, setBookingInterrupted] = useState(false)
  const [recoveringBooking, setRecoveringBooking] = useState(false)
  const [trace, setTrace] = useState<BookingTraceEvent[]>([])
  const [demo, setDemo] = useState<'hidden' | 'ready' | 'arming' | 'armed'>('hidden')

  useEffect(() => {
    if (!enabled) return
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    let socket: WebSocket
    try {
      const backendUrl = new URL(import.meta.env.VITE_BACKEND_WS_URL || `${protocol}//${window.location.host}/ws`)
      // StrictMode can replay the first connection effect. Only Reconnect reuses a call ID.
      if (attempt === 0 || !callId.current) callId.current = crypto.randomUUID()
      backendUrl.searchParams.set('call_id', callId.current)
      backendUrl.searchParams.set('speech', 'pcm24')
      if (measureLatency) backendUrl.searchParams.set('latency_timing', '1')
      socket = new WebSocket(backendUrl.href)
      socket.binaryType = 'arraybuffer'
    } catch {
      setStatus('Connection failed')
      return
    }
    currentSocket.current = socket

    const onOpen = () => setStatus('Connected')
    const onError = () => {
      setResponse(null)
      setStatus('Connection failed')
    }
    const onClose = (event: CloseEvent) => {
      if (isBookingDemoDisconnect(event)) setBookingInterrupted(true)
      setResponse(null)
      setStatus((current) => current === 'Connection failed' ? current : 'Disconnected')
    }
    const onMessage = ({ data }: MessageEvent) => {
      if (typeof data !== 'string') return
      let reply
      try {
        reply = JSON.parse(data)
      } catch {
        return
      }
      if (reply?.type === 'booking_session') {
        setResumed(reply.resumed === true)
        if (!reply.resumed) {
          setTrace([])
          setRecoveringBooking(false)
          setBookingInterrupted(false)
        }
        setDemo(reply.demo_disconnect ? 'ready' : 'hidden')
        return
      }
      if (reply?.type === 'demo_disconnect_armed') {
        setDemo('armed')
        return
      }
      if (reply?.type === 'booking_trace' && Array.isArray(reply.events)) {
        setTrace(reply.events.filter((event: BookingTraceEvent) =>
          event && typeof event.event === 'string' && typeof event.at === 'string' && typeof event.attempt_id === 'string'))
        return
      }
      if (reply?.type === 'booking_draft_error') {
        setResponse((current) => current?.kind === 'booking_confirmation' ? current : null)
        return
      }
      const version = reply?.draft_version
      if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 0) return
      const { type, turn_id: turnId, text, status, mp3_base64: base64 } = reply
      const extractionMs = duration(reply.extraction_ms)
      const audioPending = typeof reply.audio_pending === 'boolean' ? reply.audio_pending : undefined
      if (type === 'booking_draft') {
        setRestoredDraft(reply.restored ? readBookingDraft(reply.draft) : null)
        setResponse((current) => current?.version === version ? current : null)
      } else if ((type === 'booking_readback' || type === 'booking_question' || type === 'booking_response' || type === 'booking_retry')
        && typeof text === 'string' && text.trim()) {
        if (typeof turnId !== 'string') return
        const reservationId = status === 'booked' ? reply.reservation_id : undefined
        if (status === 'booked' && (typeof reservationId !== 'string' || !reservationId)) return
        setResponse({ version, turnId, text, kind: type, reservationId, audioPending, extractionMs, reservationWriteMs: duration(reply.reservation_write_ms), restored: reply.restored === true })
      } else if (type === 'booking_confirmation' && (status === 'confirmed' || status === 'declined')) {
        if (typeof turnId !== 'string') return
        const message = typeof text === 'string' && text.trim() ? text : ''
        setResponse((current) => (reply.restored && status === 'declined') ||
          (current?.version === version && current.kind === 'booking_readback')
          ? { version, turnId, text: message, kind: type, status, audioPending, extractionMs }
          : current)
      } else if (typeof type === 'string' && (type.endsWith('_audio') || type.endsWith('_audio_error') || type.endsWith('_audio_chunk') || type.endsWith('_audio_end'))) {
        const audioReceivedAt = measureLatency ? performance.now() : undefined
        const chunk = type.endsWith('_audio_chunk') ? decodePcm(reply.pcm_base64) : undefined
        const synthesisMs = duration(reply.synthesis_ms)
        setResponse((current) => {
          if (!current || current.version !== version || current.turnId !== turnId) return current
          if (current.audio || current.pcm?.done) return current
          if (type === `${current.kind}_audio_error`) return { ...current, pcm: undefined, audio: { phase: 'error' } }
          if (type === `${current.kind}_audio_chunk` && chunk) {
            return {
              ...current, audioReceivedAt: current.audioReceivedAt ?? audioReceivedAt,
              firstAudioMs: current.firstAudioMs ?? duration(reply.first_audio_ms),
              pcm: { chunks: [...(current.pcm?.chunks ?? []), chunk], done: false },
            }
          }
          if (type === `${current.kind}_audio_end` && current.pcm) {
            return { ...current, synthesisMs, pcm: { ...current.pcm, done: true } }
          }
          if (type === `${current.kind}_audio_end` || type === `${current.kind}_audio_chunk`) {
            return { ...current, pcm: undefined, audio: { phase: 'error' } }
          }
          if (type === `${current.kind}_audio`) {
            const audio = typeof base64 === 'string' && /^[A-Za-z0-9+/]+={0,2}$/.test(base64)
              ? { phase: 'ready' as const, base64 }
              : { phase: 'error' as const }
            return { ...current, audio, synthesisMs, audioReceivedAt }
          }
          return current
        })
      }
    }

    socket.addEventListener('open', onOpen)
    socket.addEventListener('error', onError)
    socket.addEventListener('close', onClose)
    socket.addEventListener('message', onMessage)
    return () => {
      currentSocket.current = null
      socket.removeEventListener('open', onOpen)
      socket.removeEventListener('error', onError)
      socket.removeEventListener('close', onClose)
      socket.removeEventListener('message', onMessage)
      if (socket.readyState < WebSocket.CLOSING) socket.close()
    }
  }, [attempt, enabled, measureLatency])

  function startFreshCall() {
    callId.current = ''
    setResponse(null)
    setRestoredDraft(null)
    setResumed(false)
    setTrace([])
    setDemo('hidden')
    setBookingInterrupted(false)
    setRecoveringBooking(false)
    setStatus('Connecting')
  }

  function reconnect() {
    setResponse(null)
    setResumed(false)
    setRestoredDraft(null)
    setDemo('hidden')
    setRecoveringBooking(bookingInterrupted)
    setStatus('Connecting')
    setAttempt((current) => current + 1)
  }

  function armDemoDisconnect() {
    if (demo !== 'ready' || currentSocket.current?.readyState !== WebSocket.OPEN) return
    currentSocket.current.send(JSON.stringify({ type: 'demo_disconnect_after_booking' }))
    setDemo('arming')
  }

  const finishRecovery = useCallback(() => {
    setRecoveringBooking(false)
    setBookingInterrupted(false)
  }, [])

  return { status, reconnect, startFreshCall, socket: currentSocket, response, restoredDraft, resumed, trace, demo, armDemoDisconnect,
    bookingInterrupted, recoveringBooking, finishRecovery }
}
