# Phase 2 deterministic booking updates

The rules are opt-in through deterministic=1 and apply only to final transcripts.
They handle narrow, explicit party-size and time updates while preserving the
existing draft application and fresh-consent checks. Bare numbers require a unique
requested field. Ambiguous changes, additional constraints, names, dates and mixed
corrections use normal extraction.

## Live comparison

Measured 30 call attempts per mode on 26–27 December 2026 against base 6eff4fe.
Both modes used fixed endpointing, Nova-3, GPT-5.4 mini and configured Aura-2
synthesis, with the same production frontend, headless Edge and WAV fixtures.
Six rounds each covered pause, in-sentence correction, ambiguous interruption,
explicit party correction and explicit time correction. Batch order reversed
each round. No measured calls were retried.

| Mode | Attempts | Passed | Failed | Completed read-backs | Median | p95 |
|---|---:|---:|---:|---:|---:|---:|
| Fixed extraction | 30 | 29 | 1 | 29 | 3.213 s | 3.875 s |
| Deterministic rules | 30 | 27 | 3 | 28 | 2.952 s | 3.481 s |

Completed-reply statistics retain the two replies from the rules-enabled call
that later failed an inventory assertion at midnight. The other three failed calls
never produced a read-back. Failure counts are reported alongside latency.
Interrupted original replies are excluded, and slow outliers are retained.
The final comparison runner exited nonzero because four calls failed.

| Scenario | Fixed median | Rules median | Completed samples fixed / rules |
|---|---:|---:|---:|
| Pause | 3.080 s | 3.078 s | 6 / 6 |
| In-sentence correction | 2.990 s | 3.034 s | 6 / 6 |
| Ambiguous interruption | 3.184 s | 3.051 s | 5 / 5 |
| Explicit party correction | 3.374 s | 1.999 s | 6 / 6 |
| Explicit time correction | 3.369 s | 1.984 s | 6 / 5 |

Explicit party/time corrections were about 1.38 seconds faster in this run.
The overall median improved 261 ms including fallback replies. The 1.5-second
target remains unmet. This run uses an expanded five-scenario mix, so its overall
median should not be compared directly with historical three-scenario Phase 0.

## Coverage and extraction

There were 11 rule hits among 46 rule attempts, including original replies later
interrupted. The other 35 attempts used full extraction, a 76.1% fallback rate.
Eleven model extractions were avoided on these supported phrases. The number of
failed calls differs between modes, so a raw difference in model-call totals
would overstate savings attributable to the rules.

Rule-hit extraction took 0.117 ms median and 0.774 ms p95. Across all completed
read-backs including misses, extraction medians were 1,077 ms with rules and
1,191 ms fixed. Eleven of 28 completed rules-enabled read-backs used the rules.
The overall 400 ms extraction budget was not reached.

Confirmation medians were 2.444 s rules and 2.465 s fixed; p95 values were 3.752 s
and 3.595 s respectively. Confirmation already skips model extraction.

## Failures and checks

Three calls stopped at the initial draft because the transcript omitted the
spoken date. The application asked for the missing date. These occurred in
fixed round five interruption, rules round four time, and rules round five
interruption. They preceded any correction rule and saved no reservation.
The available events do not distinguish capture loss from recognition error.

Rules round six pause crossed local midnight. The booking trace recorded one
reservation, but the harness compared a different calendar row after its
tomorrow index advanced. This call is still marked failed and its two completed
reply latencies remain visible. The duplicate probe was not reached.

Across the run, 57 distinct reservation commits were observed. All 56 completed
duplicate probes restored the original receipt without another reservation.
All 33 reached interruption checks passed. Every reached deterministic update
changed only its intended field and required fresh consent. These checks do not
establish general speech-recognition accuracy or production reliability.

There were also two stopped adapter preflights before the measured run, with
two completed calls each. The first had two harness failures caused by selecting
the time clip for the duplicate-yes probe. The second was stopped after two
passing calls to correct a time-format comparison. Their artifacts remain in
separate directories and are excluded from the final paired figures.

## Validation and reproduction

Passed 152 backend tests, 43 frontend tests, three browser conversation scenarios,
three offline reporter tests and a production frontend build. The added tests
cover ambiguous bare numbers, negation, extra constraints, unsupported names and
dates, field preservation, interruption and fresh consent.

Run scripts/compare_deterministic.cjs against an isolated benchmark server.
See scripts/LIVE_BENCHMARK.md. Process its combined JSONL with
scripts/report_deterministic.py. summary.json contains aggregate statistics.
Raw events and preflight artifacts remain local under .tmp.

For future runs, scripts/serve_live_benchmark.py pins the mock restaurant calendar
at startup to prevent the midnight row shift observed here. Its startup, signup,
inventory and frontend routes were smoke-tested separately. The reported run used
the earlier unpinned local server; the helper fix does not change those results.

First-round read-back medians were 3.305 s fixed and 2.782 s rules (five samples
each). Later-round medians were 3.186 s fixed and 2.958 s rules (24 and 23 samples).
These are run-order labels, not confirmed provider cache states.

Scheduled gaps over 5 ms numbered 63 fixed and 57 rules. PCM duration checks
passed on completed replies. Timing is estimated from browser/audio clocks;
no listening assessment or acoustic latency measurement was performed.
