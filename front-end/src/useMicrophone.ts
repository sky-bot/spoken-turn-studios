import { useEffect, useRef, useState } from 'react'
import captureUrl from './pcmCapture.worklet?worker&url'
import type { PcmCapture } from './pcmCaptureProtocol'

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
  const capture = useRef<PcmCapture | null>(null)
  const audioContext = useRef<AudioContext | null>(null)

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
    let worklet: AudioWorkletNode | undefined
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
      if (worklet) {
        worklet.onprocessorerror = null
        worklet.disconnect()
        worklet.port.close()
        capture.current = null
      }
      stream?.getTracks().forEach((track) => {
        track.removeEventListener('ended', onEnded)
        track.stop()
      })
      if (context && context.state !== 'closed') void context.close().catch(() => {})
      if (audioContext.current === context) audioContext.current = null
      if (stop.current === release) stop.current = null
    }

    stop.current = release
    setError('')
    setStatus('requesting')
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      if (stopped) {
        release()
        return
      }

      context = new AudioContext()
      const analyser = context.createAnalyser()
      analyser.fftSize = 1024
      const source = context.createMediaStreamSource(stream)
      source.connect(analyser)
      const samples = new Float32Array(analyser.fftSize)
      stream.getAudioTracks().forEach((track) => track.addEventListener('ended', onEnded))
      await context.audioWorklet.addModule(captureUrl)
      if (stopped) return
      worklet = new AudioWorkletNode(context, 'pcm-capture', {
        channelCount: 1,
        channelCountMode: 'explicit',
      })
      worklet.onprocessorerror = () => {
        release()
        setLevel(0)
        setError('Audio capture stopped. Enable the microphone to try again.')
        setStatus('error')
      }
      source.connect(worklet)
      // The output is silent. Connecting it keeps the capture graph rendering.
      worklet.connect(context.destination)
      await context.resume()
      if (stopped) return
      audioContext.current = context
      capture.current = { port: worklet.port, sampleRate: context.sampleRate }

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

  return { status, level, error, enable, disable, capture, audioContext }
}
