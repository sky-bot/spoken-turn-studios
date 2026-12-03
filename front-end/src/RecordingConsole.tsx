import { useBackendConnection } from './useBackendConnection'
import { useMicrophone } from './useMicrophone'
import { useRecording } from './useRecording'

export function RecordingConsole() {
  const connection = useBackendConnection()
  const microphone = useMicrophone()
  const recording = useRecording(connection.socket, microphone.capture, microphone.status === 'active')
  const { state } = recording

  return (
    <div className="studio">
      <header className="masthead">
        <div className="masthead-inner">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /><i /><i /></span>
          <p className="brand">Spoken Turn Studios</p>
        </div>
      </header>
      <main>
        <h1>Recording console</h1>
        <p className="intro">Capture a voice turn and stream it to the server.</p>
        <section className="recorder" aria-labelledby="recording-title">
          <header className="recording-header">
            <h2 id="recording-title">Microphone test</h2>
            <div className="connection-controls">
              <p className="connection" data-status={connection.status} role="status">{connection.status}</p>
              {(connection.status === 'Disconnected' || connection.status === 'Connection failed') && (
                <button type="button" onClick={connection.reconnect}>Reconnect</button>
              )}
            </div>
          </header>
          <div className="recording-stage">
            <span className="mic-icon" aria-hidden="true"><i /></span>
            <label className="recording-state" htmlFor="input-level">Microphone level</label>
            <meter id="input-level" min={0} max={100} value={microphone.level} />
            <button
              className="primary-control"
              type="button"
              disabled={microphone.status === 'requesting'}
              onClick={microphone.status === 'active' ? microphone.disable : microphone.enable}
            >
              {microphone.status === 'active' ? 'Disable microphone' :
                microphone.status === 'requesting' ? 'Requesting access…' : 'Enable microphone'}
            </button>
            {microphone.error && <p className="microphone-error" role="alert">{microphone.error}</p>}
          </div>
          <div className="recording-footer">
            <div>
              <p className="hint" id="push-to-talk-help">Hold the button or focus it and hold Space. Release to finish.</p>
              <p className="hint" aria-live="polite">
                {state.phase === 'recording' && 'Recording…'}
                {state.phase === 'finishing' && 'Finishing recording…'}
                {state.phase === 'received' && `Server received ${state.bytes.toLocaleString()} audio bytes.`}
              </p>
              {state.phase === 'error' && <p className="microphone-error" role="alert">{state.message}</p>}
            </div>
            <div className="controls">
              <button
                className="push-to-talk"
                type="button"
                aria-describedby="push-to-talk-help"
                disabled={connection.status !== 'Connected' || microphone.status !== 'active' || state.phase === 'finishing'}
                onPointerDown={(event) => {
                  if (event.button === 0 && event.isPrimary !== false && recording.start()) {
                    event.currentTarget.setPointerCapture(event.pointerId)
                  }
                }}
                onPointerUp={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) recording.stop()
                }}
                onPointerCancel={(event) => {
                  if (event.currentTarget.hasPointerCapture(event.pointerId)) recording.stop()
                }}
                onLostPointerCapture={recording.stop}
                onContextMenu={(event) => event.preventDefault()}
                onKeyDown={(event) => {
                  if (event.key !== ' ') return
                  event.preventDefault()
                  if (!event.repeat) recording.start()
                }}
                onKeyUp={(event) => {
                  if (event.key === ' ') recording.stop()
                }}
                onBlur={recording.stop}
              >Push to talk</button>
              <button type="button" disabled>Play recording</button>
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
