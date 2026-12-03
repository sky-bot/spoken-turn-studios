import { useEffect, useRef, useState, type RefObject } from 'react'
import type { CaptureCommand, CaptureMessage, PcmCapture } from './pcmCaptureProtocol'

type RecordingState =
  | { phase: 'idle' | 'recording' | 'finishing' }
  | { phase: 'received'; bytes: number }
  | { phase: 'error'; message: string }

const chunkMilliseconds = 20
const finishTimeoutMilliseconds = 5000
const maxQueuedAudioBytes = 512 * 1024

export function useRecording(
  socketRef: RefObject<WebSocket | null>,
  captureRef: RefObject<PcmCapture | null>,
  microphoneActive: boolean,
) {
  const [state, setState] = useState<RecordingState>({ phase: 'idle' })
  const active = useRef<{ stop: () => void; dispose: () => void; fail: (message: string) => void } | null>(null)

  useEffect(() => () => active.current?.dispose(), [])
  useEffect(() => {
    if (!microphoneActive) active.current?.fail('The microphone stopped before the turn finished.')
  }, [microphoneActive])

  function start() {
    const connection = socketRef.current
    const capture = captureRef.current
    if (active.current || !capture || connection?.readyState !== WebSocket.OPEN) return false

    const socket = connection
    const { port, sampleRate } = capture
    const turnId = crypto.randomUUID()
    let pcmBytes = 0
    let stopping = false
    let endSent = false
    let timeout: number | undefined

    function dispose() {
      window.clearTimeout(timeout)
      window.removeEventListener('blur', stop)
      socket.removeEventListener('close', onDisconnect)
      socket.removeEventListener('error', onDisconnect)
      socket.removeEventListener('message', onReply)
      port.removeEventListener('message', onCapture)
      active.current = null
    }

    function fail(message: string) {
      dispose()
      port.postMessage({ type: 'stop', turnId } satisfies CaptureCommand)
      // Closing an interrupted connection discards its unfinished server turn.
      if (socket.readyState === WebSocket.OPEN) socket.close()
      setState({ phase: 'error', message })
    }

    function onDisconnect() {
      fail('The connection dropped before the turn finished.')
    }

    function onReply({ data }: MessageEvent) {
      if (typeof data !== 'string') return
      let reply
      try {
        reply = JSON.parse(data)
      } catch {
        return
      }
      if (reply?.type === 'error' && (reply.turn_id === undefined || reply.turn_id === turnId)) {
        fail(`The server rejected the recording (${reply.code}).`)
      } else if (endSent && reply?.type === 'turn_ended' && reply.turn_id === turnId) {
        if (reply.received_bytes !== pcmBytes) {
          fail('The server reported a different audio byte count.')
          return
        }
        dispose()
        setState({ phase: 'received', bytes: pcmBytes })
      }
    }

    function send(data: string | ArrayBuffer) {
      if (socket.readyState !== WebSocket.OPEN) {
        onDisconnect()
        return false
      }
      try {
        socket.send(data)
        return true
      } catch {
        fail('Could not send the recording.')
        return false
      }
    }

    function onCapture({ data }: MessageEvent<CaptureMessage>) {
      if (data.turnId !== turnId || endSent) return
      if (data.type === 'pcm') {
        if (socket.bufferedAmount + data.bytes.byteLength > maxQueuedAudioBytes) {
          fail('The connection was too slow to stream the recording.')
        } else if (send(data.bytes)) {
          pcmBytes += data.bytes.byteLength
        }
      } else if (stopping) {
        endSent = send(JSON.stringify({ type: 'turn_end', turn_id: turnId, pcm_bytes: pcmBytes }))
      }
    }

    function stop() {
      if (stopping) return
      stopping = true
      setState({ phase: 'finishing' })
      port.postMessage({ type: 'stop', turnId } satisfies CaptureCommand)
      timeout = window.setTimeout(() => fail('Timed out waiting for the recording to finish.'), finishTimeoutMilliseconds)
    }

    active.current = { dispose, fail, stop }
    window.addEventListener('blur', stop)
    socket.addEventListener('close', onDisconnect)
    socket.addEventListener('error', onDisconnect)
    socket.addEventListener('message', onReply)
    port.addEventListener('message', onCapture)
    port.start()
    if (!send(JSON.stringify({
      type: 'turn_start', turn_id: turnId, sample_rate: sampleRate, channels: 1, format: 'pcm_s16le',
    }))) return false

    port.postMessage({
      type: 'start', turnId, chunkSamples: Math.max(1, Math.round(sampleRate * chunkMilliseconds / 1000)),
    } satisfies CaptureCommand)
    setState({ phase: 'recording' })
    return true
  }

  function stop() {
    active.current?.stop()
  }

  return { state, start, stop }
}
