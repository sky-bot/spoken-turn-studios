# Conversation regression results

Tested against a88f9a3 plus the suite in this PR, using Python 3.14, Node.js 24 and headless Microsoft Edge on Windows.

| Check | Result |
|---|---|
| Full backend suite | 117 passed |
| New WebSocket conversation checks | 9 passed, included in the backend total |
| Frontend unit and PCM fixture suite | 43 passed |
| Browser conversation scenarios | 3 passed |
| Frontend production build | Passed |

| Browser scenario | Status | Caller turns | Reservation commits | Duration |
|---|---|---:|---:|---:|
| pause | PASS | 2 | 1 | 23.65 s |
| correction | PASS | 2 | 1 | 25.73 s |
| interruption | PASS | 3 | 1 | 27.05 s |

The pause scenario kept the 850 ms internal pause in one request. The correction scenario produced four guests from a six-to-four self-correction. The interruption scenario cancelled both browser playback and the old server synthesis task, produced a revised read-back for six, and waited for a fresh yes. Each call saved one reservation and switched off the microphone.

Backend WebSocket checks cover four corrected fields, stale consent during an in-flight correction, repeated yes and recovery after a post-commit disconnect. Inventory and receipt assertions verify the final booking rather than only the proposed draft. The existing concurrent idempotency and capacity tests are included in the full backend run.

The browser interruption cancellation measurement was approximately 0.1 ms from delivery of the speech_started event to the JavaScript stop call. This excludes speech detection and physical audio output latency, and should not be presented as acoustic interruption latency.

The first browser attempt failed because the test selector's ellipsis was written in the wrong character encoding. The selector was corrected to an ASCII regex and all three scenarios passed on the subsequent run. The final strengthened correction assertions also passed.

Recognition, extraction and speech are scripted at the provider boundary. Browser capture, turn detection, WebSockets, state transitions, inventory and audio cancellation use the actual application. These results demonstrate regression coverage rather than live-provider quality or performance. No production application code changed. The deferred latency experiments in PRs #60-#62 and pending playback fix #64 are excluded from this base.

See ../../tests/conversation/README.md for commands and CI details. Browser sample results are in browser-results.json.
