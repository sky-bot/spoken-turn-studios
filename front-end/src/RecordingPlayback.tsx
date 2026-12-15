import { useEffect, useRef, useState } from 'react'

export function RecordingPlayback({ wav, busy, disabled = false, descriptionId, onPlayingChange }: {
  wav: Blob | null
  busy: boolean
  disabled?: boolean
  descriptionId?: string
  onPlayingChange?: (playing: boolean) => void
}) {
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!wav) return
    const url = URL.createObjectURL(wav)
    const audio = new Audio(url)
    audioRef.current = audio
    setError('')
    const onStopped = () => onPlayingChange?.(false)
    audio.onpause = audio.onended = onStopped
    audio.onerror = () => {
      onStopped()
      setError('Could not play the server recording.')
    }
    return () => {
      audioRef.current = null
      audio.onerror = audio.onpause = audio.onended = null
      onStopped()
      audio.pause()
      URL.revokeObjectURL(url)
    }
  }, [wav, onPlayingChange])

  useEffect(() => {
    if (busy) audioRef.current?.pause()
  }, [busy])

  async function play() {
    const audio = audioRef.current
    if (!audio) return
    setError('')
    try {
      audio.currentTime = 0
      onPlayingChange?.(true)
      await audio.play()
    } catch (cause) {
      if (audioRef.current !== audio) return
      onPlayingChange?.(false)
      if (cause instanceof DOMException && cause.name === 'AbortError') return
      setError('Could not play the server recording.')
    }
  }

  return (
    <>
      <button className="play-recording" type="button" disabled={disabled || !wav || busy}
        aria-describedby={descriptionId} onClick={play}><span aria-hidden="true" className="play-icon">▶</span>Play recording</button>
      {error && <p className="microphone-error" role="alert">{error}</p>}
    </>
  )
}
