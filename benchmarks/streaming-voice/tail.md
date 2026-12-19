# Live transcription investigation (#49)

Headless Edge, GPT-5.4 mini, Nova-3 and Aura-2 on Windows. Ten fresh calls in two batches of five concurrent browsers. Each used follow-up.wav then pause.wav. Set TURNS=2, DEMO_URL, BENCHMARK_CONDITION and a unique BENCHMARK_OUT per process before running npm run benchmark:voice in front-end. The correction marker enables read-back sampling on #44. The export labels actual scenarios. Timing offsets are milliseconds from live turn creation. [Raw samples](baseline.ndjson).

| Turn | n | Transcription median / p95 (ms) | Playback onset median / p95 (ms) |
|---|---:|---:|---:|
| First |10|1017 / 1246|4817 / 5181|
| Later |10|381 / 542|4061 / 4442|
| Combined |20|702 / 1187|4342 / 5061|

No failed turns or WAV fallbacks in the measured run. During setup, four repeated identical bookings timed out waiting for a sample because retry prompts were excluded. That setup was stopped. Nearest-rank p95 is sensitive to individual runs. Different input lengths confound first versus later comparisons.

The 5.14 s spike did not recur. The slowest transcription spent 1239 ms between CloseStream and the final segment. Final segment to closure took 6 ms median and 17 ms p95 overall. Keep waiting for completion to preserve corrections. There is no evidence here for racing a second paid request or accepting an early segment. Capture a slow trace before changing that policy.
