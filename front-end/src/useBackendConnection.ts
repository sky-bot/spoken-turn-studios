import { useEffect, useRef, useState } from 'react'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'

export function useBackendConnection() {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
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
    const onError = () => setStatus('Connection failed')
    const onClose = () =>
      setStatus((current) => current === 'Connection failed' ? current : 'Disconnected')

    socket.addEventListener('open', onOpen)
    socket.addEventListener('error', onError)
    socket.addEventListener('close', onClose)
    return () => {
      currentSocket.current = null
      socket.removeEventListener('open', onOpen)
      socket.removeEventListener('error', onError)
      socket.removeEventListener('close', onClose)
      if (socket.readyState < WebSocket.CLOSING) socket.close()
    }
  }, [attempt])

  function reconnect() {
    setStatus('Connecting')
    setAttempt((current) => current + 1)
  }

  return { status, reconnect, socket: currentSocket }
}
