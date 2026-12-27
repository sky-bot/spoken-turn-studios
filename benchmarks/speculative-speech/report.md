# Speculative read-back speech feasibility

The feasibility gate for issue #57 was not met in this configuration. No complete,
matching early read-back candidate was observed across 46 checks in 30 probed call
attempts. Speculative audio buffering is deferred and issue #57 remains open.
This PR adds opt-in readiness measurement and reproducible reports; it does not
implement speculative synthesis.

The probe snapshots draft state, previews only complete and available bookings,
and compares the final transcript revision, base draft version, fields and exact
read-back text. It does not mutate the real draft, confirmation or inventory.
Candidate sources are the existing provisional extraction path and stable
deterministic corrections. The latter requires two consistent interim revisions
or a 150 ms unchanged complete interim. Cancellation and final validation stop
pending callbacks, and late results after close are ignored.

## Pilot results

| Pilot | Attempts | Passed | Failed | Candidate checks | Matching candidates |
|---|---:|---:|---:|---:|---:|
| Repeated-interim stability | 10 | 8 | 2 | 14 | 0 |
| Repeated-interim or 150 ms stability | 10 | 10 | 0 | 16 | 0 |

The first pilot had two timeouts. One timed out waiting for call completion after
a booked response; the other timed out waiting for initial playback and recorded
no transcript. Their unusually long elapsed times were about 944 and 2,200 seconds.
The cause is not established. These calls remain failed in the pilot report and
are not pooled into the matched comparison. Both pilots used ordinary synthesis.

The first pilot started two provisional extraction requests with zero reuse.
The stability-wait pilot also started two with zero reuse. In the second pilot
and matched probe run, the deterministic interim path observed no eligible complete
correction revisions before normal finalization. This result points to earlier
complete transcripts and safe draft reuse as prerequisites; it does not show that
speculative synthesis is universally infeasible.

## Matched fixed-baseline comparison

The final comparison ran two alternating five-scenario rounds. Both conditions
used fixed one-second endpointing, PRECOMPUTE=1, DETERMINISTIC=1, live Nova-3,
GPT-5.4 mini, configured Aura-2 and headless Edge on Windows. Batch order reversed
in round two. A loopback server used a disposable SQLite database, pinned mock
calendar date 2026-12-27 and the production frontend. Application base was 5077069.

The fixed condition used ordinary preconnected synthesis. The probe condition
added readiness measurement only, with identical extraction options and ordinary
synthesis. This isolates feasibility instrumentation rather than testing an
unimplemented audio buffer. It is not a comparison against default extraction
with both experimental drafting options disabled.

| Mode | Attempts / passed | Read-back median / p95 | Confirmation median / p95 |
|---|---:|---:|---:|
| Fixed preconnected synthesis | 10 / 10 | 3.480 / 7.952 s | 2.962 / 4.741 s |
| Same synthesis with readiness probe | 10 / 10 | 3.400 / 9.342 s | 2.796 / 5.332 s |

All 20 calls passed, with correct mock bookings, fresh confirmation, interruption
and duplicate receipt recovery checks. No matched calls were retried. Each mode
has ten completed read-backs and ten confirmations. Interrupted initial replies
are excluded from completed-reply latency. Outliers are retained. Nearest-rank
p95 is the maximum with ten samples.

The probe recorded 40 interim revisions, 16 candidate checks and zero complete
candidates. Six checks concern original replies later interrupted, so they are
included in feasibility counts and excluded from completed-reply latency. The
optimistic hidden-startup bound is zero across all ten completed probe read-backs.
This bound is a diagnostic estimate, not an achieved speedup.

Actual ordinary synthesis startup was 317 ms median fixed and 309 ms with the
probe. Without an earlier verified candidate, there was no demonstrated window
to overlap this startup. The 80 ms end-to-end median difference cannot be
attributed to speculative synthesis, which was absent. Read-back p95 increased
in the probe run. These small samples do not establish a repeatable improvement
and the 1.5-second target remains unmet.

First-round read-back medians were 3.332 s fixed and 3.927 s probe. Second-round
medians were 3.933 s and 3.201 s, with five samples per group. These are run-order
splits, not verified provider cache states.

## Decision and verification

Do not enable speculative generation from this evidence. No speculative TTS
requests were made and no speculative PCM was generated or released. Buffer
memory, discarded synthesis billing and buffered-stream safety therefore have
not been benchmarked. The full feature would still need bounded audio storage,
voice identity checks, expiry, isolated stream cleanup, stale-packet tests and
a repeatable matched latency improvement once readiness is demonstrated.

Unit and WebSocket tests include a positive early-interim case that detects a
matching candidate through the real application path. They also verify stability,
field/text/state mismatch rejection, nonmutation of booking state, cancellation
and ignored late completion. This guards against an always-zero probe.

See comparison.json, repeated-interim-pilot.json and stability-pilot.json for
aggregate statistics. Raw events remain local in .tmp/speech-feasibility,
.tmp/speech-stability and .tmp/speech-probe-comparison. Run
scripts/compare_speech_probe.cjs against scripts/serve_live_benchmark.py, then
process samples.jsonl with scripts/report_speech_probe.py. Defaults produce ten
calls per mode for feasibility validation, not a production latency benchmark.

Validation passed 159 backend tests, 43 frontend tests, five reporter tests,
three browser conversation scenarios and a production frontend build. Timing
uses browser/audio-clock estimates. Listening quality and acoustic latency
were not assessed.
