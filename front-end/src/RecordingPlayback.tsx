import { useEffect, useRef, useState } from 'react'

export function RecordingPlayback({ wav, busy }: { wav: Blob | null; busy: boolean }) {
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!wav) return
    const url = URL.createObjectURL(wav)
    const audio = new Audio(url)
    audioRef.current = audio
    setError('')
    audio.onerror = () => setError('Could not play the server recording.')
    return () => {
      audioRef.current = null
      audio.onerror = null
      audio.pause()
      URL.revokeObjectURL(url)
    }
  }, [wav])

  useEffect(() => {
    if (busy) audioRef.current?.pause()
  }, [busy])

  async function play() {
    const audio = audioRef.current
    if (!audio) return
    setError('')
    try {
      audio.currentTime = 0
      await audio.play()
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') return
      if (audioRef.current === audio) setError('Could not play the server recording.')
    }
  }

  return (
    <>
      <button type="button" disabled={!wav || busy} onClick={play}>Play recording</button>
      {error && <p className="microphone-error" role="alert">{error}</p>}
    </>
  )
}
