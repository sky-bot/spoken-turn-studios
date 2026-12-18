# Booking response-time measurement

The [streaming comparison](../benchmarks/streaming-voice/README.md) measures the current GPT-5.4 mini path against the previous completed-file path.

The [pilot report](../benchmarks/booking-latency/pilot-report.md) and [raw samples](../benchmarks/booking-latency/pilot-samples.json) are the 30 successful turns collected on 13 December 2026. They used headless Edge on Windows, a virtual microphone feeding the real AudioWorklet, Deepgram Nova-3 transcription, local Ollama qwen3:4b-instruct extraction, and Deepgram Aura-2 synthesis. The pilot predates the current GPT-5.4 mini default and read-back interruption. Treat it as a historical baseline, not a measurement of the current default model. Two hands-free correction attempts timed out and were excluded; the report records them.

## Collect a new run

Open the app with `?latency=1` after signing in. This enables stage timing in the WebSocket and stores samples in the tab's session storage. Normal calls follow the same audio and booking flow. A sample includes the selected model, input mode, scenario, whether it was the first submitted turn after refresh, and its playback clock source. Keep one model per run and clear `booking-latency-samples` before changing conditions.

- For a follow-up question, use [follow-up.wav](../tests/fixtures/latency/follow-up.wav) with a fresh draft.
- For a correction, first create a read-back, then set `sessionStorage.setItem('booking-latency-scenario', 'correction')` and play [correction.wav](../tests/fixtures/hands-free/correction.wav). Clear that marker before another scenario.
- For confirmation, use [pause.wav](../tests/fixtures/hands-free/pause.wav) to prepare a draft, wait for the read-back, then play [confirmation.wav](../tests/fixtures/latency/confirmation.wav).

Use the same input device or virtual microphone, volume, browser, network, and provider configuration for every run. In push-to-talk, release on a consistent cue after the last word. In hands-free, let the detector end the turn. Start each scenario with an empty draft. Refresh before trials you want classified as first turns. Confirmations necessarily follow a draft and are later turns. Collect at least 20 successful samples per applicable group for a more useful p95, and record failed attempts separately.

Export with `copy(sessionStorage.getItem('booking-latency-samples'))` in browser DevTools, save it as `latency.json`, then run:

```powershell
python scripts/report_booking_latency.py latency.json --conditions "Browser, OS, microphone or loopback, provider models, network, repeat count, and detector settings"
```

The script reports median, nearest-rank p95, and stage sample count by model, input mode, scenario, and first versus later turn. Confirmation skips extraction. Reservation write is measured separately when a booking is committed. Text-only replies and failed playbacks have no playback sample.

## Timing definitions and limits

The browser estimates the last voiced sample by scanning 10 ms PCM windows backward from the returned WAV's end. It aligns that sample with the microphone stop time. End-of-turn is the interval from that estimated last word to hands-free detection or push-to-talk release. The Deepgram transcription wait after turn end, booking extraction, reservation write, first speech chunk, and full synthesis use server monotonic durations. The browser playback stage starts when the first audio chunk arrives, or when the complete MP3 arrives for a provider without streaming.

For autoplay, the browser maps `AudioBufferSourceNode.start()` to the output clock with `AudioContext.getOutputTimestamp()`. If the output clock is unavailable, it adds the browser's reported audio latency to the playback request timestamp and labels the sample `estimated`. This is an estimate of browser playback onset. It does not measure sound at the speaker or leading silence encoded in the response. The historical pilot waits for a complete MP3. The current Deepgram path plays 24 kHz PCM chunks as they arrive and retains a complete WAV for replay.
