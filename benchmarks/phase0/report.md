# Phase 0 live benchmark, 26 December 2026

Application base ae16334, benchmark harness 1ac867c. One baseline configuration,
30 calls in ten rounds, ten each for pauses, corrections and read-back interruption.
Live Deepgram Nova-3, GPT-5.4 mini, configured Aura-2 synthesis, fixed 1,000 ms
endpoint. Experimental endpoint, provisional extraction and spoken lead were disabled.
Edge headless on Windows, production frontend, isolated loopback server and SQLite
database. Accounts and mock inventory were disposable. No calls were retried.

| Reply | Completed samples | Median | Nearest-rank p95 |
|---|---:|---:|---:|
| Verified read-back | 30 | 3.463 s | 9.354 s |
| Confirmation | 30 | 3.172 s | 5.473 s |
| Paused-request read-back | 10 | 3.739 s | 9.166 s |
| In-sentence correction read-back | 10 | 3.292 s | 9.853 s |
| Revised read-back after interruption | 10 | 3.569 s | 8.642 s |

All 30 calls passed and all 30 reconnect-and-repeat-yes probes restored the receipt
without another reservation or inventory decrement. All ten interruption checks
passed and every original call ended with the microphone off.

Ten initial replies stopped by interruption are excluded from completed-reply
statistics. The 60 completed replies comprise 30 read-backs and 30 confirmations.
Duplicate probes are excluded from response-time samples. Filler onset is excluded.

## Read-back stage medians

| Stage | Median |
|---|---:|
| End-of-turn wait | 1,000 ms |
| Transcription after release | 668 ms |
| Booking extraction | 1,314 ms |
| Synthesis to first PCM | 310 ms |
| Browser playback | 91 ms |

Stage medians do not necessarily sum to the end-to-end median. Full synthesis
overlaps playback and is excluded from the first-audio critical path.

The slowest read-back was 9.853 s in round six. Transcription took 6.861 s,
including 4.935 s between turn end and the audio close signal, followed by 1.924 s
through finalization. Extraction took 1.400 s. These markers identify a send-tail
outlier but cannot distinguish provider backpressure, transport or local scheduling.

## Startup order and playback

The first round (three calls) had read-back median 3.553 s and confirmation median
3.232 s. The remaining 27 calls had medians 3.381 s and 3.113 s respectively.
These labels reflect run order, not verified provider cache state. Each call used
a fresh browser context.

Across 60 completed replies, 12,856 scheduled PCM chunks had 61 gaps over 5 ms,
totaling 4,365 ms, with a maximum gap of 171 ms. Completed PCM duration was preserved
within one sample. Browser stop commands occurred 29.4–49.8 ms after injected caller
onset. These are browser/audio-clock estimates, not acoustic cutoff measurements.
Listening assessment was not performed.

## Reproduce and interpretation

Follow scripts/LIVE_BENCHMARK.md with ROUNDS=10 and a fresh output directory.
Raw JSONL and summary are retained locally in .tmp/live-30. Raw transcripts and
browser events are excluded from this public report.

This is a single baseline run. It does not demonstrate an improvement or a causal
regression against earlier runs. The median verified read-back target below 1.5 s
remains unmet. Endpoint wait, extraction and transcription tails remain priorities.
A future candidate needs an alternating matched comparison against this baseline.

The production frontend build and two offline reporter tests passed. The live
harness exited successfully after exactly 30 calls with zero failed calls.
