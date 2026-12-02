import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

function RecordingConsole() {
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
            <p className="connection" role="status">Disconnected</p>
          </header>
          <div className="recording-stage">
            <span className="mic-icon" aria-hidden="true"><i /></span>
            <p className="recording-state">Microphone disabled</p>
            <button className="primary-control" type="button" disabled>Enable microphone</button>
          </div>
          <div className="recording-footer">
            <p className="hint">Recording requires microphone access and a server connection.</p>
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

const root = document.getElementById('root')
if (!root) throw new Error('Missing app root')

createRoot(root).render(
  <StrictMode>
    <RecordingConsole />
  </StrictMode>,
)
