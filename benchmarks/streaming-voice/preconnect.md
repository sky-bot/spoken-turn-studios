# First reply with speech preconnection

[Raw browser samples](preconnect.ndjson). Windows Edge, four concurrent browsers, fresh Hands-free calls using pause.wav with GPT-5.4 mini and live Deepgram. Both #52 and #53 experiments disabled. Use npm run benchmark:voice with DEMO_URL, BENCHMARK_OUT and BENCHMARK_CONDITION. Compare against 498c281 with PRECOMPUTE=0 (replace the hardcoded precompute=1 on that revision).

| Version | Completed / attempted | First PCM median | Last word to playback median / max |
|---|---:|---:|---:|
| Control |8/8|1363 ms|4115 / 4691 ms|
| Preconnected |8/9|350 ms|3278 / 3714 ms|

One 40 s browser sample timeout of unknown cause, followed by a successful retry. Times describe completed calls only. Sequential groups and small samples limit attribution. The socket opens when a turn starts, with no speech request until text is available. Unused sockets expire after 30 s.
