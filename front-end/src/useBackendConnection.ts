import { useEffect, useRef, useState } from 'react'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'
type BookingReadback = {
  version: number
  text: string
  status: 'pending' | 'confirmed' | 'declined'
}

export function useBackendConnection() {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
  const [readback, setReadback] = useState<BookingReadback | null>(null)
  const [attempt, setAttempt] = useState(0)
  const currentSocket = useRef<WebSocket | null>(null)

  useEffect(() => {
    const backendUrl = import.meta.env.VITE_BACKEND_WS_URL || 'ws://127.0.0.1:8000/ws'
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
        setReadback({ version, text: reply.text, status: 'pending' })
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
  }, [attempt])

  function reconnect() {
    setReadback(null)
    setStatus('Connecting')
    setAttempt((current) => current + 1)
  }

  return { status, reconnect, socket: currentSocket, readback }
}
