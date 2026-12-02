import { useEffect, useRef, useState } from 'react'

type MicrophoneStatus = 'idle' | 'requesting' | 'active' | 'error'

function microphoneError(error: unknown) {
  if (error instanceof DOMException) {
    switch (error.name) {
      case 'NotAllowedError':
        return 'Microphone access was denied. Allow access in your browser and try again.'
      case 'NotFoundError':
        return 'No microphone was found. Connect one and try again.'
      case 'NotReadableError':
        return 'The microphone is unavailable. Check whether another app is using it.'
    }
  }
  return 'Could not start the microphone. Check your audio settings and try again.'
}

export function useMicrophone() {
  const [status, setStatus] = useState<MicrophoneStatus>('idle')
  const [level, setLevel] = useState(0)
  const [error, setError] = useState('')
  const stop = useRef<(() => void) | null>(null)

  useEffect(() => () => stop.current?.(), [])

  function disable() {
    stop.current?.()
    setLevel(0)
    setStatus('idle')
  }

  async function enable() {
    if (stop.current) return
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      setError('Microphone access requires a supported browser on HTTPS or the local development URL.')
      setStatus('error')
      return
    }

    let stream: MediaStream | undefined
    let context: AudioContext | undefined
    let frame: number | undefined
    let stopped = false
    const onEnded = () => {
      release()
      setLevel(0)
      setError('The microphone was disconnected. Check the device and try again.')
      setStatus('error')
    }

    function release() {
      stopped = true
      if (frame !== undefined) cancelAnimationFrame(frame)
      stream?.getTracks().forEach((track) => {
        track.removeEventListener('ended', onEnded)
        track.stop()
      })
      if (context && context.state !== 'closed') void context.close().catch(() => {})
      if (stop.current === release) stop.current = null
    }

    stop.current = release
    setError('')
    setStatus('requesting')
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (stopped) {
        release()
        return
      }

      context = new AudioContext()
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      context.createMediaStreamSource(stream).connect(analyser)
      const samples = new Float32Array(analyser.fftSize)
      stream.getAudioTracks().forEach((track) => track.addEventListener('ended', onEnded))
      await context.resume()
      if (stopped) return

      function measure() {
        analyser.getFloatTimeDomainData(samples)
        let sum = 0
        for (const sample of samples) sum += sample * sample
        setLevel(Math.min(100, Math.round(Math.sqrt(sum / samples.length) * 100)))
        frame = requestAnimationFrame(measure)
      }

      setStatus('active')
      measure()
    } catch (cause) {
      if (stopped) return
      release()
      setError(microphoneError(cause))
      setStatus('error')
    }
  }

  return { status, level, error, enable, disable }
}
