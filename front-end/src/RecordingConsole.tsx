import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { BookingDraftPanel } from './BookingDraftPanel'
import { useBackendConnection } from './useBackendConnection'
import { useMicrophone } from './useMicrophone'
import { useReadbackAutoplay } from './useReadbackAutoplay'
import { useRecording } from './useRecording'
import { RecordingPlayback } from './RecordingPlayback'
import { TurnTimings } from './TurnTimings'

export function RecordingConsole({ authorized, onAuthRequired, accountControls, accountStatus }: {
  authorized: boolean
  onAuthRequired: () => void
  accountControls?: ReactNode
  accountStatus?: ReactNode
}) {
  const connection = useBackendConnection(authorized)
  const microphone = useMicrophone()
  const recording = useRecording(connection.socket, microphone.capture, microphone.status === 'active')
  const { state, transcript, timing } = recording
  const disconnected = connection.status === 'Disconnected' || connection.status === 'Connection failed'
  const needsReconnect = connection.bookingInterrupted && disconnected
  const recovering = connection.recoveringBooking && !disconnected
  const bookingDraft = needsReconnect ? null : connection.restoredDraft
    ? { phase: 'received' as const, draft: connection.restoredDraft } : recording.bookingDraft
  const finishing = state.phase === 'finishing' || state.phase === 'awaiting-wav'
  const busy = state.phase === 'recording' || finishing
  const micActive = microphone.status === 'active'
  const canRecord = authorized && micActive && connection.status === 'Connected' && !finishing && !recovering
  const readbackPlayer = useRef<HTMLAudioElement | null>(null)
  const [interruptedReadbackId, setInterruptedReadbackId] = useState<string>()
  const response = connection.response
  const responseAudio = response?.audio?.phase === 'ready' ? response.audio.base64 : undefined
  const responseTitle = response?.kind === 'booking_readback' ? 'Booking read-back'
    : response?.kind === 'booking_question' ? 'Booking question'
      : response?.kind === 'booking_response' ? 'Booking outcome'
        : response?.kind === 'booking_retry' ? 'Agent response' : 'Booking confirmation'
  const autoplay = useReadbackAutoplay(
    microphone.audioContext,
    !busy && microphone.status === 'active' && (response?.restored || interruptedReadbackId !== response?.turnId)
      ? responseAudio : undefined,
    response?.turnId,
  )
  const { finishRecovery } = connection
  const recoveredTurnId = response?.restored && response.reservationId ? response.turnId : undefined
  useEffect(() => {
    if (!recovering || connection.status !== 'Connected') return
    if (recoveredTurnId && (!micActive || response?.audio?.phase === 'error' || autoplay.settledTurnId === recoveredTurnId)) {
      finishRecovery()
      return
    }
    if (autoplay.playing) return
    // Speech generation has a server deadline; allow a small margin for delivery and decoding.
    const deadline = window.setTimeout(finishRecovery, 15_000)
    return () => window.clearTimeout(deadline)
  }, [recovering, connection.status, recoveredTurnId, micActive, response?.audio?.phase,
    autoplay.playing, autoplay.settledTurnId, finishRecovery])

  const attachReadbackPlayer = useCallback((player: HTMLAudioElement | null) => {
    readbackPlayer.current = player
    return () => {
      player?.pause()
      readbackPlayer.current = null
    }
  }, [])

  function startRecording() {
    autoplay.stop()
    readbackPlayer.current?.pause()
    window.speechSynthesis?.cancel()
    setInterruptedReadbackId(response?.turnId)
    return recording.start()
  }

  function prepareToTalk() {
    if (!authorized) onAuthRequired()
    else if (!recovering && !micActive) void microphone.enable()
  }

  return (
    <div className="studio">
      <header className="masthead">
        <div className="masthead-inner">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /><i /><i /></span>
          <p className="brand">Spoken Turn Studios</p>
          {accountControls}
        </div>
      </header>
      <main>
        <h1>Recording console</h1>
        <p className="intro">Capture a voice turn and play back the server’s recording.</p>
        {accountStatus}
        <section className="recorder" aria-labelledby="recording-title">
          <header className="recording-header">
            <h2 id="recording-title">Microphone test</h2>
            <div className="connection-controls">
              {authorized ? (
                <p className="connection" data-status={connection.status} role="status">{recovering ? connection.status === 'Connected' ? 'Recovering your booking confirmation…' : 'Reconnecting…' : connection.status}</p>
              ) : (
                <button type="button" onClick={onAuthRequired}>Sign in to connect</button>
              )}
              {authorized && disconnected && (
                <button type="button" onClick={() => { recording.clearDraft(); connection.reconnect() }}>Reconnect</button>
              )}
            </div>
          </header>
          {needsReconnect && (
            <p className="booking-draft hint" role="alert">Connection interrupted. Reconnect to recover your booking.</p>
          )}
          {connection.resumed && !recovering && !needsReconnect && <p className="booking-draft hint">{response?.reservationId ? 'Call resumed. Booking confirmation recovered.' : 'Call resumed. Repeat any turn that was interrupted.'}</p>}
          {connection.demo !== 'hidden' && connection.status === 'Connected' && (
            <div className="booking-draft">
              <button type="button" disabled={connection.demo !== 'ready' || busy} onClick={connection.armDemoDisconnect}>
                Simulate disconnect after booking
              </button>
              {connection.demo === 'armed' && <p className="hint">The next successful booking will disconnect before the outcome is sent.</p>}
            </div>
          )}
          <div className="recording-stage">
            <span className="mic-icon" aria-hidden="true"><i /></span>
            <label className="recording-state" htmlFor="input-level">Microphone level</label>
            <meter id="input-level" min={0} max={100} value={microphone.level} />
            <button
              id="enable-microphone"
              className="primary-control"
              type="button"
              disabled={microphone.status === 'requesting'}
              onClick={!authorized ? onAuthRequired : microphone.status === 'active' ? microphone.disable : microphone.enable}
            >
              {microphone.status === 'active' ? 'Disable microphone' :
                microphone.status === 'requesting' ? 'Requesting access…' : 'Enable microphone'}
            </button>
            {microphone.error && <p className="microphone-error" role="alert">{microphone.error}</p>}
          </div>
          <div className="recording-footer">
            <div>
              <p className="hint" id="push-to-talk-help">
                {!authorized ? 'Sign in to use Push to talk.'
                  : !micActive ? 'Select Push to talk to enable the microphone.'
                    : 'Hold the button or focus it and hold Space. Release to finish.'}
              </p>
              <p className="hint" aria-live="polite">
                {state.phase === 'recording' && 'Recording…'}
                {state.phase === 'finishing' && 'Finishing recording…'}
                {state.phase === 'awaiting-wav' && `Server received ${state.bytes.toLocaleString()} audio bytes. Waiting for the recording…`}
                {state.phase === 'received' && `Server received ${state.bytes.toLocaleString()} audio bytes.`}
              </p>
              {state.phase === 'error' && <p className="microphone-error" role="alert">{state.message}</p>}
            </div>
            <div className="controls">
              <button
                className="push-to-talk"
                type="button"
                aria-describedby="push-to-talk-help"
                disabled={recovering || microphone.status === 'requesting' || (micActive && !canRecord)}
                onClick={prepareToTalk}
                onPointerDown={(event) => {
                  if (canRecord && event.button === 0 && event.isPrimary !== false && startRecording()) {
                    event.currentTarget.setPointerCapture(event.pointerId)
                  }
                }}
                onPointerUp={(event) => {
                  if (authorized && event.currentTarget.hasPointerCapture(event.pointerId)) recording.stop()
                }}
                onPointerCancel={(event) => {
                  if (authorized && event.currentTarget.hasPointerCapture(event.pointerId)) recording.stop()
                }}
                onLostPointerCapture={recording.stop}
                onContextMenu={(event) => event.preventDefault()}
                onKeyDown={(event) => {
                  if (!canRecord || event.key !== ' ') return
                  event.preventDefault()
                  if (!event.repeat) startRecording()
                }}
                onKeyUp={(event) => {
                  if (event.key === ' ') recording.stop()
                }}
                onBlur={recording.stop}
              >Push to talk</button>
              <RecordingPlayback wav={recording.wav} busy={busy} />
            </div>
          </div>
          {(transcript || bookingDraft) && (
            <div className={bookingDraft ? 'turn-results has-draft' : 'turn-results'}>
              {transcript && (
                <section className="transcript" aria-labelledby="transcript-title">
                  <h3 id="transcript-title">Transcript</h3>
                  <p aria-live="polite">
                    {transcript.phase === 'pending' && 'Transcribing…'}
                    {transcript.phase === 'received' && (transcript.text || 'No speech detected.')}
                    {transcript.phase === 'error' && transcript.message}
                  </p>
                </section>
              )}
              {bookingDraft && <BookingDraftPanel state={bookingDraft} />}
            </div>
          )}
          <div aria-live="polite">
            {response && (
              <section className="booking-draft" aria-labelledby="booking-response-title">
                <h3 id="booking-response-title">{responseTitle}</h3>
                {response.text && <p>{response.text}</p>}
                {response.reservationId && (
                  <p className="hint">Reservation ID <code>{response.reservationId}</code></p>
                )}
                {responseAudio && (
                  <audio
                    key={response.turnId}
                    aria-label={`${responseTitle} audio`}
                    ref={attachReadbackPlayer}
                    src={`data:audio/mpeg;base64,${responseAudio}`}
                    controls={!busy && !autoplay.playing}
                    onPlay={autoplay.stop}
                  />
                )}
                {autoplay.playing && <p className="hint">Playing response…</p>}
                {response.audio?.phase === 'error' && (
                  <>
                    <p className="hint">{responseTitle} audio is unavailable.</p>
                    {window.speechSynthesis && response.text && (
                      <button type="button" disabled={busy} onClick={() => {
                        window.speechSynthesis.cancel()
                        window.speechSynthesis.speak(new SpeechSynthesisUtterance(response.text))
                      }}>Play response with browser voice</button>
                    )}
                  </>
                )}
                <p className="hint">
                  {response.kind === 'booking_readback' && 'Say “Yes” or “No” in a separate recording.'}
                  {response.status === 'confirmed' && 'Booking draft confirmed.'}
                  {response.status === 'declined' && 'Booking draft declined. Say what needs to change.'}
                </p>
              </section>
            )}
          </div>
          {connection.trace.length > 0 && (
            <details className="booking-draft">
              <summary>Call trace</summary>
              <ol>
                {connection.trace.map((event, index) => (
                  <li key={`${event.at}-${index}`}>
                    {event.event.replaceAll('_', ' ')} · <code>{event.attempt_id}</code>
                  </li>
                ))}
              </ol>
            </details>
          )}
          {timing && <TurnTimings timing={timing} />}
        </section>
      </main>
    </div>
  )
}
