import { useEffect, useRef, useState } from 'react'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'
type BookingReadback = {
  version: number
  turnId: string
  text: string
  status: 'pending' | 'confirmed' | 'declined'
  audio?: { phase: 'ready'; src: string } | { phase: 'error' }
}

export function useBackendConnection(enabled: boolean) {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
  const [readback, setReadback] = useState<BookingReadback | null>(null)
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
      setReadback(null)
      setStatus('Connection failed')
    }
    const onClose = () => {
      setReadback(null)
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
        setReadback((current) => current?.status === 'pending' ? null : current)
        return
      }
      const version = reply?.draft_version
      if (typeof version !== 'number' || !Number.isSafeInteger(version) || version < 0) return
      if (reply.type === 'booking_draft') {
        setReadback((current) => current?.version === version ? current : null)
      } else if (reply.type === 'booking_readback' && typeof reply.text === 'string' && reply.text.trim()) {
        if (typeof reply.turn_id !== 'string') return
        setReadback({ version, turnId: reply.turn_id, text: reply.text, status: 'pending' })
      } else if (reply.type === 'booking_readback_audio' || reply.type === 'booking_readback_audio_error') {
        const audio: BookingReadback['audio'] = reply.type === 'booking_readback_audio'
          ? typeof reply.mp3_base64 === 'string' && /^[A-Za-z0-9+/]+={0,2}$/.test(reply.mp3_base64)
            ? { phase: 'ready', src: `data:audio/mpeg;base64,${reply.mp3_base64}` }
            : { phase: 'error' }
          : { phase: 'error' }
        setReadback((current) => current?.version === version &&
          current.turnId === reply.turn_id && current.status === 'pending'
          ? { ...current, audio }
          : current)
      } else if (reply.type === 'booking_confirmation' && (reply.status === 'confirmed' || reply.status === 'declined')) {
        setReadback((current) => current?.version === version ? { ...current, status: reply.status } : current)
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
    setReadback(null)
    setStatus('Connecting')
    setAttempt((current) => current + 1)
  }

  return { status, reconnect, socket: currentSocket, readback }
}
