import { useEffect, useState } from 'react'

type ConnectionStatus = 'Connecting' | 'Connected' | 'Disconnected' | 'Connection failed'

export function useBackendConnection() {
  const [status, setStatus] = useState<ConnectionStatus>('Connecting')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const backendUrl = import.meta.env.VITE_BACKEND_WS_URL || 'ws://127.0.0.1:8000/ws'
    let socket: WebSocket
    try {
      socket = new WebSocket(backendUrl)
    } catch {
      setStatus('Connection failed')
      return
    }

    const onOpen = () => setStatus('Connected')
    const onError = () => setStatus('Connection failed')
    const onClose = () =>
      setStatus((current) => current === 'Connection failed' ? current : 'Disconnected')

    socket.addEventListener('open', onOpen)
    socket.addEventListener('error', onError)
    socket.addEventListener('close', onClose)
    return () => {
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

  return { status, reconnect }
}
