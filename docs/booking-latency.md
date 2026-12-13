# Booking response-time baseline

Open the preview with \`?latency=1\` to collect timing samples in the browser's session storage. Samples contain timings and scenario labels and are retained across refreshes in that tab. Normal calls use the same audio and booking flow.

- Reuse the spoken test WAVs with the same input method for each run. Play \`tests/fixtures/latency/follow-up.wav\` for a follow-up question. Play the Hands-free regression \`correction.wav\` after setting \`sessionStorage.setItem('booking-latency-scenario', 'correction')\` in the console. For a confirmed booking, use the regression \`pause.wav\` to prepare the draft and play \`tests/fixtures/latency/confirmation.wav\` once the read-back finishes.
- Start each scenario with an empty draft. Use the same input device or loopback and keep volume, browser, provider models, and network consistent. For Push-to-talk, release on a consistent cue at the last word. For Hands-free, let the detector submit automatically.
- Record whether each run uses a freshly loaded page. The browser labels the first submitted turn after a refresh. A confirmation follows a draft turn, so this flow only records later-turn confirmations. For stable p95, collect at least 20 successful samples per applicable group and keep failed attempts in the run notes.
- Export the session in browser DevTools with \`copy(sessionStorage.getItem('booking-latency-samples'))\`, save it as \`latency.json\`, then run:

\`\`\`powershell
python scripts/report_booking_latency.py latency.json --conditions "Browser, OS, microphone/loopback, providers and models, network, repeat count, and detector settings"
\`\`\`

The report groups by input mode, scenario, and first versus later turn. It shows the median, nearest-rank p95, and sample count for every stage. Confirmation turns skip extraction by design. Text-only and failed playbacks have no playback sample.

The browser estimates the last voiced sample by scanning 10 ms PCM windows from the end of the returned recording and aligning the last window above the estimated room noise to the capture flush timestamp. End-of-turn time is measured from that estimate to Hands-free detection or Push-to-talk release. Provider stages use server-side monotonic durations. For autoplay, the browser maps the Web Audio source start onto the output clock with \`AudioContext.getOutputTimestamp()\`. If unavailable, it adds reported audio latency to the playback request timestamp and labels the result as estimated. For streaming playback the browser stage starts when the first PCM packet reaches the WebSocket handler. The browser captures onset once, then saves the sample at stream completion to include total synthesis time. Failed and interrupted streams can be absent. The legacy MP3 path starts this stage at complete clip delivery. These are browser output estimates. Speaker output and silence encoded inside a response clip are outside the measurement.

The browser requests `speech=pcm24` on its WebSocket. A response has zero or more `_audio_chunk` events followed by `_audio_end` or `_audio_error`, scoped to the original turn and draft version. Each payload carries base64 mono signed 16-bit little-endian PCM. The last buffer may be short. Starting another turn cancels outstanding synthesis without an end packet.

With timing enabled, `firstAudioMs` ends when the server has the first playable buffer. `synthesisMs` runs from the same start through stream exhaustion, including delivery backpressure. They overlap. `transcriptionMs` is the post-submission wait for final text. `reservationWriteMs` times the mock service book operation on the successful confirmation, excluding response generation and reconnect replay.
