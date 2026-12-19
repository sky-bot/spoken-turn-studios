import { useCallback, useEffect, useEffectEvent, useRef, useState, type ReactNode } from 'react'
import { saveLatencySample } from './bookingLatency'
import { BookingDraftPanel } from './BookingDraftPanel'
import { useBackendConnection } from './useBackendConnection'
import { useMicrophone } from './useMicrophone'
import { useReadbackAutoplay } from './useReadbackAutoplay'
import { useStreamedSpeech } from './useStreamedSpeech'
import { useRecording } from './useRecording'
import { RecordingPlayback } from './RecordingPlayback'
import { TurnTimings } from './TurnTimings'
import type { CaptureCommand, SpeechMessage } from './pcmCaptureProtocol'

export function RecordingConsole({ authorized, onAuthRequired, accountControls, accountStatus }: {
  authorized: boolean
  onAuthRequired: () => void
  accountControls?: ReactNode
  accountStatus?: ReactNode
}) {
  const [callEnded, setCallEnded] = useState(false)
  const [bookingModel, setBookingModel] = useState("gpt-5.4-mini")
  const measureLatency = new URLSearchParams(window.location.search).get('latency') === '1'
  const connection = useBackendConnection(authorized && !callEnded, bookingModel, measureLatency)
  const microphone = useMicrophone()
  const recording = useRecording(connection.socket, microphone.capture, microphone.status === 'active', measureLatency)
  const { state, transcript, timing } = recording
  const [handsFree, setHandsFree] = useState(false)
  const [manualReadback, setManualReadback] = useState(false)
  const [browserVoice, setBrowserVoice] = useState(false)
  const [userPlayback, setUserPlayback] = useState(false)
  const nextListenerId = useRef(0)
  const disconnected = connection.status === 'Disconnected' || connection.status === 'Connection failed'
  const needsReconnect = connection.bookingInterrupted && disconnected
  const recovering = connection.recoveringBooking && !disconnected
  const bookingDraft = needsReconnect ? null : connection.restoredDraft
    ? { phase: 'received' as const, draft: connection.restoredDraft } : recording.bookingDraft
  const finishing = state.phase === 'finishing' || state.phase === 'awaiting-wav'
  const busy = state.phase === 'recording' || finishing
  const micActive = microphone.status === 'active'
  const readbackPlayer = useRef<HTMLAudioElement | null>(null)
  const [interruptedReadbackId, setInterruptedReadbackId] = useState<string>()
  const response = connection.response
  const bookingComplete = Boolean(response?.reservationId)
  const responseAudio = response?.audio?.phase === 'ready' ? response.audio.base64 : undefined
  const responseTitle = response?.kind === 'booking_readback' ? 'Booking read-back'
    : response?.kind === 'booking_question' ? 'Booking question'
      : response?.kind === 'booking_response' ? 'Booking outcome'
        : response?.kind === 'booking_retry' ? 'Agent response' : 'Booking confirmation'
  const autoplay = useReadbackAutoplay(
    microphone.audioContext,
    !response?.streamedAudio && !busy && microphone.status === 'active' && (response?.restored || interruptedReadbackId !== response?.turnId)
      ? responseAudio : undefined,
    response?.turnId,
    measureLatency,
  )
  const lead = connection.lead
  const intro = useStreamedSpeech(microphone.audioContext, lead?.turnId, lead?.chunks, true,
    !busy && micActive && !disconnected && lead?.turnId !== interruptedReadbackId, measureLatency)
  const stopDetachedLead = useEffectEvent(() => intro.stop())
  useEffect(() => {
    if (!micActive || disconnected || !lead) stopDetachedLead()
  }, [micActive, disconnected, lead])
  const sameLead = !!lead && lead.turnId === response?.turnId && intro.playback?.turnId === lead.turnId
  const streamed = useStreamedSpeech(microphone.audioContext, response?.turnId, response?.audioChunks,
    response?.audio !== undefined, !busy && microphone.status === 'active' &&
    (response?.restored || interruptedReadbackId !== response?.turnId), measureLatency,
    lead && lead.turnId === response?.turnId ? intro.endsAt : 0)
  const playback = streamed.playback ?? autoplay.playback
  useEffect(() => {
    const sample = timing?.benchmark
    if (!timing || !sample || sample.lastVoiceAt === undefined || !playback || !response ||
      response.audio?.phase !== 'ready' ||
      playback.turnId !== sample.turnId || response.turnId !== sample.turnId || response.audioReceivedAt === undefined) return

    const scenario = response.reservationId ? 'confirmation'
      : response.kind === 'booking_question' ? 'follow-up'
        : response.kind === 'booking_readback' && window.sessionStorage.getItem('booking-latency-scenario') === 'correction'
          ? 'correction' : undefined
    if (!scenario) return

    saveLatencySample({
      turnId: sample.turnId, mode: sample.mode, model: bookingModel,
      endpointMs: sample.endpointMs, firstAfterRefresh: sample.firstAfterRefresh, scenario, clock: playback.clock,
      endOfTurnMs: timing.releasedAt - sample.lastVoiceAt,
      transcriptionMs: timing.transcriptionRequestMs,
      extractionMs: response.extractionMs,
      reservationWriteMs: response.reservationWriteMs,
      synthesisMs: response.synthesisMs,
      firstAudioMs: response.firstAudioMs,
      browserPlaybackMs: playback.onsetAt - response.audioReceivedAt,
      lastWordToPlaybackMs: playback.onsetAt - sample.lastVoiceAt,
      ...(sameLead && intro.playback && lead && {
        leadMs: intro.playback.onsetAt - sample.lastVoiceAt,
        gapMs: Math.max(0, playback.onsetAt - intro.playback.onsetAt - atob(lead.chunks[0]).length / 48),
      }),
    })
  }, [playback, response, timing, bookingModel, lead, intro.playback, sameLead])
  const responsePlaying = intro.playing || autoplay.playing || streamed.playing || manualReadback || browserVoice || userPlayback
  const responsePending = response?.audio?.phase === 'ready'
    ? interruptedReadbackId !== response.turnId && autoplay.settledTurnId !== response.turnId &&
      streamed.settledTurnId !== response.turnId
    : response?.audioPending && !response.audio && interruptedReadbackId !== response.turnId
  const agentBusy = recording.processing || responsePending || responsePlaying
  function endCall() {
    recording.cancelHandsFree()
    setHandsFree(false)
    microphone.disable()
    setCallEnded(true)
  }

  const closeCompletedCall = useEffectEvent(endCall)
  useEffect(() => {
    if (!bookingComplete || callEnded || recovering || connection.status !== 'Connected') return
    if (!micActive || (!busy && !agentBusy)) {
      closeCompletedCall()
      return
    }
    if (busy || recording.processing || responsePlaying) return
    // Allow the audio delivery or decoding to settle before closing a booked call.
    const deadline = window.setTimeout(closeCompletedCall, 15_000)
    return () => window.clearTimeout(deadline)
  }, [bookingComplete, callEnded, recovering, connection.status, micActive, busy, agentBusy,
    recording.processing, responsePlaying])
  const canRecord = authorized && micActive && !callEnded && connection.status === 'Connected' &&
    !finishing && !recovering && !bookingComplete
  const readbackBargeIn = response?.kind === 'booking_readback' &&
    (autoplay.playing || streamed.playing || manualReadback || browserVoice)
  const listening = handsFree && canRecord && (!agentBusy || readbackBargeIn || intro.playing)
  const handleSpeech = useEffectEvent((message: SpeechMessage) => {
    if (!listening) return
    if (message.type === 'speech_started') startRecording(true)
    else recording.stop()
  })

  const { capture } = microphone
  useEffect(() => {
    const port = capture.current?.port
    if (!listening || !port) return
    const listenerId = ++nextListenerId.current
    const onSpeech = ({ data }: MessageEvent<SpeechMessage>) => {
      if (data.listenerId === listenerId) handleSpeech(data)
    }
    port.addEventListener('message', onSpeech)
    port.start()
    const predictive = new URLSearchParams(window.location.search).get('adaptive') === '2'
    port.postMessage({ type: 'listen', listenerId, predictive } satisfies CaptureCommand)
    return () => {
      port.removeEventListener('message', onSpeech)
      port.postMessage({ type: 'listen', listenerId: null } satisfies CaptureCommand)
    }
  }, [capture, listening])

  const { finishRecovery } = connection
  const recoveredTurnId = response?.restored && response.reservationId ? response.turnId : undefined
  useEffect(() => {
    if (!recovering || connection.status !== 'Connected') return
    if (recoveredTurnId && (!micActive || response?.audioPending === false || response?.audio?.phase === 'error' ||
      autoplay.settledTurnId === recoveredTurnId || streamed.settledTurnId === recoveredTurnId)) {
      finishRecovery()
      return
    }
    if (autoplay.playing || streamed.playing) return
    // Speech generation has a server deadline; allow a small margin for delivery and decoding.
    const deadline = window.setTimeout(finishRecovery, 15_000)
    return () => window.clearTimeout(deadline)
  }, [recovering, connection.status, recoveredTurnId, micActive, response?.audio?.phase,
    response?.audioPending, autoplay.playing, autoplay.settledTurnId, streamed.playing,
    streamed.settledTurnId, finishRecovery])

  const attachReadbackPlayer = useCallback((player: HTMLAudioElement | null) => {
    readbackPlayer.current = player
    return () => {
      player?.pause()
      readbackPlayer.current = null
      setManualReadback(false)
    }
  }, [])

  function startRecording(handsFreeTurn = false) {
    const interruptedReadback = response?.kind === 'booking_readback' && responsePlaying
    intro.stop()
    autoplay.stop()
    streamed.stop()
    readbackPlayer.current?.pause()
    window.speechSynthesis?.cancel()
    setBrowserVoice(false)
    setInterruptedReadbackId(intro.playing ? lead?.turnId : response?.turnId)
    return recording.start(handsFreeTurn, interruptedReadback)
  }

  function enableMicrophone() {
    if (callEnded) {
      connection.startFreshCall()
      recording.reset()
      setInterruptedReadbackId(undefined)
      setCallEnded(false)
    }
    void microphone.enable()
  }

  function prepareToTalk() {
    if (!authorized) onAuthRequired()
    else if (!recovering && !micActive) enableMicrophone()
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
                <p className="connection" data-status={callEnded ? 'Call ended' : connection.status} role="status">{callEnded ? 'Call ended' : recovering ? connection.status === 'Connected' ? 'Recovering your booking confirmation…' : 'Reconnecting…' : connection.status}</p>
              ) : null}
              {authorized && disconnected && !callEnded && (
                <button type="button" onClick={() => { recording.clearDraft(); connection.reconnect() }}>Reconnect</button>
              )}
            </div>
          </header>
          {!authorized && (
            <div className="sign-in-banner">
              <div><strong>Ready to make a reservation?</strong><p>Sign in to use the microphone and booking agent.</p></div>
              <button type="button" onClick={onAuthRequired}>Sign in to start</button>
            </div>
          )}
          <div className="model-choices">
            <div className="model-picker">
              <div className="model-copy">
                <label id="booking-model-heading" htmlFor="booking-model">Booking model</label>
                <p className="model-helper">Choose how reservation details are extracted.</p>
              </div>
              <select id="booking-model" className="model-select" disabled={micActive || busy || agentBusy || recovering}
              value={bookingModel} onChange={(event) => {
                connection.startFreshCall()
                recording.reset()
                setBookingModel(event.target.value)
              }}>
              <option value="local">Local LLM</option>
              <option value="gpt-6-luna">GPT-6 Luna</option>
              <option value="gpt-5.4-mini">GPT-5.4 mini</option>
              <option value="gpt-6.1-terra">GPT-6.1 Terra</option>
            </select>
            </div>
            <p className="model-summary">
              {bookingModel === 'local' ? <><strong>Free</strong> Runs on this machine.</>
                : <><strong>{bookingModel === 'gpt-5.4-mini' ? 'Recommended' : 'Selected model'}</strong>
                    {bookingModel === 'gpt-6-luna' ? ' $0.10 input · $0.50 output'
                      : bookingModel === 'gpt-5.4-mini' ? ' $0.75 input · $4.50 output'
                        : ' $1.00 input · $5.00 output'} per 1M tokens.</>}
            </p>
            <p className="model-pricing-note">Model charges apply to booking detail extraction. <a href="https://developers.openai.com/api/docs/pricing" target="_blank" rel="noreferrer">Current pricing</a></p>
          </div>
          {connection.modelError && <p className="booking-draft hint" role="alert">{connection.modelError}</p>}
          {needsReconnect && (
            <p className="booking-draft hint" role="alert">Connection interrupted. Reconnect to recover your booking.</p>
          )}
          {connection.resumed && !recovering && !needsReconnect && <p className="booking-draft hint">{response?.reservationId ? 'Call resumed. Booking confirmation recovered.' : 'Call resumed. Repeat any turn that was interrupted.'}</p>}
          {!callEnded && connection.demo !== 'hidden' && connection.status === 'Connected' && (
            <div className="booking-draft">
              <button type="button" disabled={connection.demo !== 'ready' || busy} onClick={connection.armDemoDisconnect}>
                Simulate disconnect after booking
              </button>
              {connection.demo === 'armed' && <p className="hint">The next successful booking will disconnect before the outcome is sent.</p>}
            </div>
          )}
          <div className="recording-stage" data-listening={listening && !busy}>
            <span className="mic-icon" aria-hidden="true"><i /></span>
            {handsFree && (
              <div className="hands-free-status" aria-live="polite">
                <strong>Hands-free is on</strong>
                <span>
                  {state.phase === 'recording' ? 'Recording…'
                    : bookingComplete ? 'Finishing your call…'
                    : finishing || agentBusy ? 'Waiting for the agent…'
                    : listening ? 'Listening…' : 'Paused'}
                </span>
              </div>
            )}
            <label className="recording-state" htmlFor="input-level">Microphone level</label>
            <p className="microphone-status" aria-live="polite">{microphone.status === 'error' ? 'Permission denied' : micActive ? handsFree ? 'Microphone on' : 'Listening…' : 'Microphone off'}</p>
            <meter id="input-level" role="meter" aria-label="Microphone level" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={microphone.level} min={0} max={100} value={microphone.level} data-active={micActive} />
            <button
              id="enable-microphone"
              className="primary-control"
              type="button"
              disabled={!authorized || microphone.status === 'requesting'}
              aria-describedby={!authorized ? 'signed-out-controls-help' : undefined}
              onClick={() => {
                if (!authorized) onAuthRequired()
                else if (micActive) {
                  if (response?.reservationId) endCall()
                  else {
                    recording.cancelHandsFree()
                    setHandsFree(false)
                    microphone.disable()
                  }
                } else enableMicrophone()
              }}
            >
              {microphone.status === 'active' ? 'Disable microphone' :
                microphone.status === 'requesting' ? 'Requesting access…' : 'Enable microphone'}
            </button>
            {microphone.error && <p className="microphone-error" role="alert">{microphone.error}</p>}
          </div>
          <div className="recording-footer">
            {!authorized && <span id="signed-out-controls-help" className="visually-hidden">Sign in to use this.</span>}
            <div>
              <p className="hint" id="push-to-talk-help">
                {!authorized ? null : handsFree
                  ? 'Speak when you see Listening. Pause to send your turn. Hands-free stays on between turns.'
                  : !micActive ? 'Select Push to talk to enable the microphone.'
                    : 'Hold the button or focus it and hold Space. Release to finish.'}
              </p>
              <p className="hint" aria-live="polite">
                {!handsFree && state.phase === 'recording' && 'Recording…'}
                {state.phase === 'finishing' && 'Finishing recording…'}
                {state.phase === 'awaiting-wav' && `Server received ${state.bytes.toLocaleString()} audio bytes. Waiting for the recording…`}
                {state.phase === 'received' && `Server received ${state.bytes.toLocaleString()} audio bytes.`}
              </p>
              {state.phase === 'error' && <p className="microphone-error" role="alert">{state.message}</p>}
            </div>
            <div className="controls">
              <button
                className="hands-free-toggle"
                type="button"
                role="switch"
                aria-checked={handsFree}
                aria-describedby={!authorized ? 'signed-out-controls-help' : undefined}
                disabled={!authorized || !micActive || recovering || bookingComplete || (!handsFree && (!canRecord || busy))}
                onClick={() => {
                  if (handsFree) recording.cancelHandsFree()
                  setHandsFree(!handsFree)
                }}
              ><span className="hands-free-icon" aria-hidden="true">◉</span><span>Hands-free</span><span className="switch-track" aria-hidden="true"><i /></span></button>
              {!handsFree && <button
                className="push-to-talk"
                type="button"
                aria-describedby={!authorized ? 'signed-out-controls-help' : 'push-to-talk-help'}
                disabled={!authorized || recovering || microphone.status === 'requesting' || (micActive && !canRecord)}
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
              ><span className="action-mic-icon" aria-hidden="true">●</span>Push to talk</button>}
              <RecordingPlayback wav={recording.wav} busy={busy || (handsFree && agentBusy && !userPlayback)} disabled={!authorized}
                descriptionId={!authorized ? 'signed-out-controls-help' : undefined}
                onPlayingChange={setUserPlayback} />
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
                    src={`data:audio/${response.audio?.phase === 'ready' ? response.audio.format : 'mpeg'};base64,${responseAudio}`}
                    controls={!busy && !autoplay.playing && !streamed.playing && (!handsFree || (!recording.processing && !userPlayback && !browserVoice))}
                    onPlay={() => { setManualReadback(true); autoplay.stop(); streamed.stop() }}
                    onPause={() => setManualReadback(false)}
                    onEnded={() => setManualReadback(false)}
                    onError={() => setManualReadback(false)}
                  />
                )}
                {(autoplay.playing || streamed.playing) && <p className="hint">Playing response…</p>}
                {response.audio?.phase === 'error' && (
                  <>
                    <p className="hint">{responseTitle} audio is unavailable.</p>
                    {window.speechSynthesis && response.text && (
                      <button type="button" disabled={busy || (handsFree && responsePlaying)} onClick={() => {
                        window.speechSynthesis.cancel()
                        const utterance = new SpeechSynthesisUtterance(response.text)
                        utterance.onend = utterance.onerror = () => setBrowserVoice(false)
                        setBrowserVoice(true)
                        window.speechSynthesis.speak(utterance)
                      }}>Play response with browser voice</button>
                    )}
                  </>
                )}
                <p className="hint">
                  {response.kind === 'booking_readback' && (handsFree
                    ? 'Speak to correct a detail during the read-back, or answer after it finishes.'
                    : 'Say “Yes” or “No” in a separate recording.')}
                  {response.status === 'confirmed' && 'Booking draft confirmed.'}
                  {response.status === 'declined' && 'Booking draft declined. Say what needs to change.'}
                </p>
              </section>
            )}
          </div>
          {callEnded && <p className="booking-draft hint">Microphone is off. Enable it to start a new call.</p>}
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
