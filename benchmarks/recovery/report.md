# Live clarification recovery verification

PR #73 was merged as 5077069. Deterministic updates remain opt-in. This follow-up
adds benchmark and regression coverage for the existing clarification flow.

On 27 December 2026, 30 live calls passed with no retries or failures, covering
15 calls in default mode and 15 with deterministic=1. Five rounds alternated
three-call batches and reversed mode order each round.

| Scenario | Default | Opt-in |
|---|---:|---:|
| Missing date, then caller supplies date | 5/5 | 5/5 |
| Ambiguous time, then caller supplies AM/PM | 5/5 | 5/5 |
| Early yes before date clarification, then fresh yes | 5/5 | 5/5 |

The deliberately incomplete caller clips caused the agent to ask for the missing
field without producing a complete read-back or saving a reservation. The caller
then supplied the date or explicit time. Every recovery preserved the other
fields, increased the draft version, read back the completed details and required
a fresh yes. All ten early-yes turns left the request unconfirmed and inventory
unchanged.

There were 100 caller turns across 30 calls and 30 distinct reservation receipts.
All 30 reconnect-and-repeat-yes probes restored the receipt without another
reservation or inventory decrement. The runner exited successfully.

Both modes used live Nova-3 transcription, GPT-5.4 mini extraction, configured
Aura-2 synthesis, fixed one-second endpointing and headless Edge on Windows.
The frontend was a production build. A separate loopback server used a disposable
SQLite database and pinned the mock restaurant calendar to 2026-12-27. Five time
answers bypassed extraction in opt-in mode; default mode had no rule markers.

| Reply measured from the caller's last word | Default median / p95 | Opt-in median / p95 |
|---|---:|---:|
| Clarification question | 3.272 / 4.517 s | 3.317 / 5.037 s |
| Verified read-back after clarification | 3.405 / 7.213 s | 3.275 / 4.155 s |
| Final booking confirmation | 2.406 / 3.944 s | 2.698 / 5.293 s |

Each latency row has 15 samples per mode. Nearest-rank p95 is the maximum for
these small groups. Clarification audio is classified separately from verified
read-back; the silent early-yes turns produce no audio latency sample. Outliers
are retained. These timings do not establish a performance improvement or satisfy
the 1.5-second response target.

This is controlled recovery validation with synthetic callers. It demonstrates
what happens when a usable transcript lacks a required detail. It does not fix
or identify the capture or recognition cause of the earlier missing-date failures.
It also does not test arbitrary provider outages, all caller accents or acoustic
microphone-to-speaker latency. Listening quality was not assessed.

Reproduce with scripts/serve_live_benchmark.py and scripts/compare_recovery.cjs,
then pass the combined samples.jsonl to scripts/report_recovery.py. The runner
defaults to 30 attempts total, rather than 30 per mode. See scripts/LIVE_BENCHMARK.md.
Raw events remain local in .tmp/recovery-comparison. summary.json contains only
aggregate statistics; fixture text and generation instructions are checked in.

Validation passed 160 backend tests, 43 frontend tests, two Node recovery-assertion
tests, five Python reporter tests, three existing browser conversation scenarios
and the production build. Eight new WebSocket
cases cover date/time clarification, early yes and fresh consent in both modes.
CI also runs the benchmark assertions and reporters.
