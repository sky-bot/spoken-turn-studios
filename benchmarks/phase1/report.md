# Phase 1 live turn-completion experiment

The predictive candidate remains opt-in. In a matched 30-call-per-mode run its
read-back median improved by 99 ms while p95 increased by 1.452 s. The median
last-word-to-transcript interval barely changed and missed the 400 ms goal.
Do not enable this mode by default on the basis of these results. Issue #58
remains open for a reliable latency improvement.

## Results in seconds

| Mode | Calls | Read-back median | Read-back p95 | Confirmation median | Confirmation p95 |
|---|---:|---:|---:|---:|---:|
| Historical Phase 0 | 30 | 3.463 | 9.354 | 3.172 | 5.473 |
| Fresh fixed baseline | 30 | 3.064 | 3.833 | 2.449 | 3.166 |
| Predictive candidate | 30 | 2.965 | 5.285 | 2.465 | 4.534 |

Historical Phase 0 was measured at a different time. It is context, not a paired
control. The fresh fixed baseline is the control for this experiment.

| Read-back interval or stage | Fresh fixed median | Predictive median |
|---|---:|---:|
| Last word to usable transcript | 1.327 | 1.308 |
| Endpoint wait | 1.000 | 1.000 |
| Transcription after release | 0.325 | 0.304 |
| Extraction | 1.211 | 1.220 |
| Synthesis to first PCM | 0.310 | 0.306 |
| Browser playback | 0.092 | 0.089 |

Stage medians do not necessarily add to the end-to-end median. Full synthesis
overlaps playback. The combined last-word-to-transcript interval prevents a
shortened endpoint from hiding a longer transcription tail.

| Scenario | Fixed median | Predictive median |
|---|---:|---:|
| Pause | 3.193 | 2.505 |
| In-sentence correction | 2.966 | 3.082 |
| Revised read-back after interruption | 3.074 | 3.014 |

There were eight covered-final reuses among 30 predictive completed read-backs,
and no reuses among confirmations. Fourteen original-turn transcript messages
recorded a Finalize flush. The majority of replies retained normal finalization.
This limited reuse explains why a promising paused-request result did not produce
a large overall median improvement.

## Protocol and correctness

On 26 December 2026, ran against application base 6eff4fe with the Phase 1 changes,
live Nova-3, GPT-5.4 mini and the configured Aura-2 voice, using headless Edge on
Windows and a production frontend. Same fixtures, providers and isolated loopback
server were used for both modes. No speculative extraction or spoken lead was
enabled. Each mode had ten pause, ten correction and ten interruption calls.
Each batch contained three calls, with fixed/predictive order reversed each round.

All 60 paired calls and all 60 reconnect-and-repeat-yes probes passed. Expected
draft fields, explicit consent, inventory, receipt recovery and microphone
closeout were checked. All 20 interruptions passed. No calls were retried.
Ten interrupted initial replies per mode are excluded from completed-reply timing.
There are 30 completed read-backs and 30 confirmations per mode.

A further three-call existing adaptive-mode check passed, as did predictive
fan-only and silence replays with zero turns. Its read-back median was 3.013 s (p95 3.224 s), and confirmation median was
3.013 s (p95 3.122 s). Its small sample is a smoke check,
not an estimate suitable for ranking modes.

The backend suite passed 120 tests, frontend 51 tests, and the browser conversation
suite all three scenarios. Production frontend build passed. Scripted tests do not
establish live speech quality. The browser regression suite ran alongside the first
fixed live batch, adding a small potential local-load confound.

## Outliers and startup order

The slowest fixed read-back was 6.374 s in interruption round eight, including
3.920 s transcription with a 2.280 s send tail and 1.638 s finalization tail.
The slowest predictive read-back was 8.155 s in interruption round ten, including
5.625 s transcription with a 4.341 s send tail and 1.283 s finalization tail.
These markers do not distinguish transport, backpressure or local scheduling.
All outliers remain in the results. The p95 difference alone does not prove the
candidate caused a regression, but it prevents claiming a reliable improvement.

First-round read-back medians were 2.961 s fixed and 3.021 s predictive (three
calls each). Later-round medians were 3.075 s and 2.963 s (27 calls each). These are
run-order splits, not verified provider cache states. Calls used fresh browser
contexts but shared a server process.

Scheduled playback gaps over 5 ms numbered 60 fixed and 61 predictive. Completed
PCM duration checks passed. No listening assessment was performed. Timing uses
browser/audio-clock estimates and does not establish acoustic output latency.

## Reproduction

Follow scripts/LIVE_BENCHMARK.md and run scripts/compare_live.cjs with a fresh
COMPARISON_DIR. ROUNDS defaults to ten, generating 30 calls per mode. The combined
JSONL can be processed with scripts/report_main_live.py. The committed summary.json
contains aggregate statistics only. Local raw events remain in .tmp/phase1-*.

The candidate uses adaptive=2. It requests a non-closing Finalize after 180 ms
quiet PCM when the transcript appears complete, continues capture and accepts
only a final covering the latest voiced PCM. Speech resumption invalidates reuse.
Missing acknowledgements, unstable details and incomplete coverage fall back to
normal CloseStream finalization. Push-to-talk stays manual.
