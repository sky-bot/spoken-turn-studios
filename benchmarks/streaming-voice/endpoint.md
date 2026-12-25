# Adaptive endpoint pilot

Enable with ?adaptive=1. A complete answer hint allows 400 ms silence. After a pause of 600 ms and another clause of at least 600 ms with transcript evidence, allow 650 ms. Otherwise retain 1000 ms. The endpointMs sample encodes the selected rule. A second long hesitation could still split a sentence. Leave opt-in pending broader caller tests.

[Browser samples](endpoint.ndjson), 10 fresh Hands-free calls per condition, five concurrent Edge browsers, pause.wav, GPT-5.4 mini, Nova-3 and Aura-2. Median / nearest-rank p95 in ms. With ten samples p95 is the maximum. No timeouts. The final ten read-backs all contained four guests under Priya.

| Version | Silence | Post-turn recognition | Last word to playback |
|---|---:|---:|---:|
| #51 |1005 / 1010|296 / 467|4093 / 4511|
| Completion hints only |1000 / 1010|663 / 831|4658 / 5571|
| Provider endpointing at 200 ms |1000 / 1000|681 / 1022|4501 / 4872|
| Adaptive |650 / 650|863 / 1171|4385 / 4853|

The shorter wait did not improve overall onset in these sequential runs. The browser benchmark enables the experiment. Run npm run benchmark:voice with DEMO_URL, BENCHMARK_CONDITION and BENCHMARK_OUT set. Use the #51 checkout for baseline.
