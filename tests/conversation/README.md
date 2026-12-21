# Conversation regression suite

The suite checks application behavior through the actual WebSocket, booking conversation, inventory, browser microphone worklet and playback hooks. Speech recognition and extraction use scripted responses. Silent PCM exercises streamed playback and cancellation. No external API credentials or paid calls are required.

## Coverage

| Scenario | Checked behavior |
|---|---|
| 850 ms pause | One caller request and one initial draft; no booking before yes |
| In-sentence six-to-four correction | One draft for four, with the expected date, time and name |
| Corrections to party size, time, name and date | New draft version, fresh consent and correct final inventory |
| Speaking over read-back | Old audio sources stop, old synthesis cancels, old audio chunks stop, corrected details get a new read-back |
| Early yes during a pending correction | Cannot confirm the newer read-back |
| Repeated yes | One reservation ID and one inventory decrement |
| Disconnect after booking write | Reconnect restores the same receipt; replaying yes cannot book again |

## Run locally

Use Python 3.14 and Node.js 24. From the repository root:

```powershell
python -m pip install -r backend/requirements-dev.txt
npm ci --prefix front-end
node front-end/node_modules/playwright-core/cli.js install chromium
python -m pytest -q
npm test --prefix front-end
npm run build --prefix front-end
npm run test:conversation --prefix front-end
```

If the backend dependencies are in a virtual environment, set CONVERSATION_PYTHON to that environment's absolute Python executable path. To use an installed Edge browser, set PLAYWRIGHT_CHANNEL to msedge. CI installs Chromium and its system dependencies with --with-deps.

The browser runner starts its own loopback-only test server on an available port, uses a disposable SQLite database and unique test accounts, and shuts the server down afterward. Do not point it at the real application or production data. Test control endpoints exist only in tests/conversation/server.py.

Results are written to tests/conversation/artifacts/results.json. Failure screenshots, WebSocket events and the server log are retained in that ignored directory. CONVERSATION_RESULTS_DIR can override the artifact directory. An assertion failure or unexpected turn makes the process exit with a nonzero status. The runner continues the other browser cases so failures remain individually visible.

## CI

.github/workflows/conversation-regression.yml runs backend tests, frontend tests, a production build and all three browser scenarios on pull requests. It also runs on pushes to main and codex/preconnect-voice. Results and failure diagnostics are uploaded as the conversation-regression artifact.

## Interpretation

Browser interruption timing measures the time from the worklet's speech_started event arriving in JavaScript to the old AudioBufferSourceNode.stop call. It excludes acoustic detection time and device output latency. The 500 ms assertion guards delayed cancellation and is not a voice-latency benchmark.

The suite validates deterministic conversation mechanics. It does not establish live OpenAI or Deepgram accuracy, perceptual audio quality, network robustness or a response-time percentile. The separately existing PCM fixture tests and reservation concurrency tests also run in CI.
