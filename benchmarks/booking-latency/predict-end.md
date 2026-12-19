# Predictive Hands-free endpoint browser pilot

Median verified playback was 76 ms later than the fixed one-second endpoint (3161 to 3237 ms). A provider final covered the last voiced PCM frame before browser release on 2 of 6 read-backs. Those turns skipped waiting for the socket close handshake. The remaining turns retained normal finalization. The 400 ms median transcript goal was missed. The 850 ms pause and six-to-four correction each produced one read-back for four under Priya. Fan and silence produced zero turns after adjusting for noise that begins after calibration. The timing batch spanned this onset adjustment. The full fixture suite was also replayed separately after the adjustment.

| Mode | Turn | n | First sound | Verified | p95 verified | To transcript | Browser queue | Early finals |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed, lead off | First | 4 | 3161 | 3161 | 3241 | 1671 | 88 | 0 |
| Predictive, lead off | First | 4 | 3492 | 3492 | 5002 | 1642 | 92 | 1 |
| Fixed, lead off | Warm | 2 | 3108 | 3108 | 3252 | 1535 | 88 | 0 |
| Predictive, lead off | Warm | 2 | 2747 | 2747 | 3082 | 1271 | 86 | 1 |
| Fixed, lead off | All | 6 | 3161 | 3161 | 3252 | 1656 | 88 | 0 |
| Predictive, lead off | All | 6 | 3237 | 3237 | 5002 | 1605 | 89 | 2 |

Times are milliseconds from estimated last voice to browser playback. Columns show medians except nearest-rank p95, which is the maximum for these small groups. To transcript combines the pause and post-release transcription. Browser queue starts at the first received read-back audio. Verified means draft playback, before confirmation or reservation write.

## Method

Compared with d5bf5f3 using Edge, Hands-free, the pause fixture, GPT-5.4 mini, live Deepgram and speech preconnect. Provisional extraction stayed off. Four new calls and two second-turn read-backs per condition. The warm calls first played follow-up.wav. Only checked read-backs enter the table. The first-turn and warm batches ran concurrently, alongside some fixture checks. Conditions alternated within each batch. Provider jitter, shared load and small sample size limit attribution. These are separate experiments. Do not add their deltas.

Run npm run benchmark:voice in front-end with DEMO_URL pointing at the served build and BENCHMARK_OUT pointing at a new JSONL file. Set TURNS to 1 or 2. Set LEAD=0 and ADAPTIVE=2 for predictive or ADAPTIVE=0 for fixed. FIXTURE also accepts correction, fan and silence for single-turn regression checks.

## Read-back samples in milliseconds

```csv
mode, turn, endpoint, stt, extraction, first_pcm, browser_queue, first_sound, verified
Predictive, First, 1000, 920, 1140, 390, 96, 3592, 3592
Fixed off, First, 1000, 699, 1031, 307, 87, 3171, 3171
Predictive, First, 1000, 558, 2978, 309, 94, 5002, 5002
Fixed off, First, 1010, 744, 901, 368, 84, 3151, 3151
Predictive, First, 1000, 725, 1147, 388, 86, 3392, 3392
Fixed off, First, 1000, 643, 1087, 364, 89, 3241, 3241
Predictive, First, 1000, 0, 1098, 300, 90, 2552, 2552
Fixed off, First, 1000, 451, 1090, 359, 94, 3043, 3043
Fixed off, Warm, 1010, 658, 1114, 332, 90, 3252, 3252
Predictive, Warm, 890, 0, 1092, 301, 84, 2412, 2412
Predictive, Warm, 1000, 651, 981, 313, 88, 3082, 3082
Fixed off, Warm, 1010, 392, 1125, 302, 87, 2963, 2963
```
