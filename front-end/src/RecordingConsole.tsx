import { useBackendConnection } from './useBackendConnection'
import { useMicrophone } from './useMicrophone'

export function RecordingConsole() {
  const connection = useBackendConnection()
  const microphone = useMicrophone()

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
        <p className="intro">Capture a voice turn and play back the audio received by the server.</p>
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
            <p className="hint">Push-to-talk and playback are coming in the next recording update.</p>
            <div className="controls">
              <button type="button" disabled>Push to talk</button>
              <button type="button" disabled>Play recording</button>
            </div>
          </div>
        </section>
      </main>
    </div>
  )
}
