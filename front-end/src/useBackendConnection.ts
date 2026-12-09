import { useEffect, useRef, useState } from 'react'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'
type BookingResponse = {
  version: number
  turnId: string
  text: string
  kind: 'booking_question' | 'booking_readback' | 'booking_confirmation' | 'booking_response'
  status?: 'confirmed' | 'declined'
  reservationId?: string
  audio?: { phase: 'ready'; base64: string } | { phase: 'error' }
}

export function useBackendConnection(enabled: boolean) {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
  const [response, setResponse] = useState<BookingResponse | null>(null)
  const [attempt, setAttempt] = useState(0)
  const currentSocket = useRef<WebSocket | null>(null)
  useEffect(() => {
    if (!enabled) return
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const backendUrl = import.meta.env.VITE_BACKEND_WS_URL || `${protocol}//${window.location.host}/ws`
    let socket: WebSocket
    try {
      socket = new WebSocket(backendUrl)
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
    const onClose = () => {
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
      if (reply?.type === 'booking_draft_error') {
        setResponse((current) => current?.kind === 'booking_confirmation' ? current : null)
        return
      }
      const version = reply?.draft_version
      if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 0) return
      const { type, turn_id: turnId, text, status, mp3_base64: base64 } = reply
      if (type === 'booking_draft') {
        setResponse((current) => current?.version === version ? current : null)
      } else if ((type === 'booking_readback' || type === 'booking_question' || type === 'booking_response')
        && typeof text === 'string' && text.trim()) {
        if (typeof turnId !== 'string') return
        const reservationId = status === 'booked' ? reply.reservation_id : undefined
        if (status === 'booked' && (typeof reservationId !== 'string' || !reservationId)) return
        setResponse({ version, turnId, text, kind: type, reservationId })
      } else if (type === 'booking_confirmation' && (status === 'confirmed' || status === 'declined')) {
        if (typeof turnId !== 'string') return
        const message = typeof text === 'string' && text.trim() ? text : ''
        setResponse((current) => current?.version === version && current.kind === 'booking_readback'
          ? { version, turnId, text: message, kind: type, status }
          : current)
      } else if (typeof type === 'string' && (type.endsWith('_audio') || type.endsWith('_audio_error'))) {
        setResponse((current) => {
          if (!current || current.version !== version || current.turnId !== turnId) return current
          if (type === `${current.kind}_audio_error`) return { ...current, audio: { phase: 'error' } }
          if (type === `${current.kind}_audio`) {
            const audio = typeof base64 === 'string' && /^[A-Za-z0-9+/]+={0,2}$/.test(base64)
              ? { phase: 'ready' as const, base64 }
              : { phase: 'error' as const }
            return { ...current, audio }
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
  }, [attempt, enabled])

  function reconnect() {
    setResponse(null)
    setStatus('Connecting')
    setAttempt((current) => current + 1)
  }

  return { status, reconnect, socket: currentSocket, response }
}
