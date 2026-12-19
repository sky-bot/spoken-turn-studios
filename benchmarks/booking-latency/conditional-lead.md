# Conditional acknowledgement browser pilot

Median verified playback was 180 ms earlier than the immediate acknowledgement (3312 to 3132 ms). The conditional lead played on 0 of 6 eligible read-backs. First sound moved from 1832 to 3132 ms. The queue shrank, but suppressing filler also increases initial silence. An earlier 1.35 s trial frequently queued speech just before extraction completed. The 2 s grace period starts at fresh extraction and does not delay a ready draft. Slow-path behaviour is covered by a blocked-extraction test.

| Mode | Turn | n | First sound | Verified | p95 verified | To transcript | Browser queue | Leads |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Fixed, immediate lead | First | 4 | 1832 | 3312 | 3411 | 1657 | 188 | 4 |
| Fixed, lead off | First | 4 | 3161 | 3161 | 3241 | 1671 | 88 | 0 |
| Conditional lead | First | 4 | 3226 | 3226 | 3882 | 1555 | 91 | 0 |
| Fixed, immediate lead | Warm | 2 | 2401 | 3881 | 4672 | 2247 | 243 | 2 |
| Fixed, lead off | Warm | 2 | 3108 | 3108 | 3252 | 1535 | 88 | 0 |
| Conditional lead | Warm | 2 | 3132 | 3132 | 3162 | 1568 | 88 | 0 |
| Fixed, immediate lead | All | 6 | 1832 | 3312 | 4672 | 1657 | 197 | 6 |
| Fixed, lead off | All | 6 | 3161 | 3161 | 3252 | 1656 | 88 | 0 |
| Conditional lead | All | 6 | 3132 | 3132 | 3882 | 1568 | 91 | 0 |

Times are milliseconds from estimated last voice to browser playback. Columns show medians except nearest-rank p95, which is the maximum for these small groups. To transcript combines the pause and post-release transcription. Browser queue starts at the first received read-back audio. Verified means draft playback, before confirmation or reservation write.

## Method

Compared with d5bf5f3 using Edge, Hands-free, the pause fixture, GPT-5.4 mini, live Deepgram and speech preconnect. Provisional extraction stayed off. Four new calls and two second-turn read-backs per condition. The warm calls first played follow-up.wav. Only checked read-backs enter the table. The first-turn and warm batches ran concurrently, alongside some fixture checks. Conditions alternated within each batch. Provider jitter, shared load and small sample size limit attribution. These are separate experiments. Do not add their deltas.

Run npm run benchmark:voice in front-end with DEMO_URL pointing at the served build and BENCHMARK_OUT pointing at a new JSONL file. Set TURNS to 1 or 2. Set LEAD=1 for conditional and LEAD=0 for off. The base benchmark hardcodes the immediate lead.

## Read-back samples in milliseconds

```csv
mode, turn, endpoint, stt, extraction, first_pcm, browser_queue, first_sound, verified
Conditional, First, 1010, 1123, 1255, 345, 91, 3882, 3882
Immediate, First, 1000, 629, 1088, 323, 172, 1801, 3282
Fixed off, First, 1000, 699, 1031, 307, 87, 3171, 3171
Conditional, First, 1000, 453, 1129, 345, 94, 3082, 3082
Fixed off, First, 1010, 744, 901, 368, 84, 3151, 3151
Immediate, First, 1000, 443, 1162, 289, 117, 1792, 3272
Conditional, First, 1000, 444, 920, 291, 89, 2790, 2790
Immediate, First, 1000, 763, 1062, 289, 237, 1931, 3411
Fixed off, First, 1000, 643, 1087, 364, 89, 3241, 3241
Conditional, First, 1000, 657, 1275, 293, 91, 3371, 3371
Fixed off, First, 1000, 451, 1090, 359, 94, 3043, 3043
Immediate, First, 1010, 675, 1064, 303, 204, 1863, 3343
Fixed off, Warm, 1010, 658, 1114, 332, 90, 3252, 3252
Immediate, Warm, 1010, 445, 920, 358, 296, 1611, 3091
Conditional, Warm, 1000, 575, 1018, 301, 85, 3102, 3102
Conditional, Warm, 1000, 561, 1062, 394, 91, 3162, 3162
Immediate, Warm, 1000, 2039, 1042, 345, 189, 3192, 4672
Fixed off, Warm, 1010, 392, 1125, 302, 87, 2963, 2963
```
