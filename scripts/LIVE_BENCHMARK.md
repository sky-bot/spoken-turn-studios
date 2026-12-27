# Live voice latency benchmark

Run against an isolated loopback application with a disposable SQLite database,
mock reservation inventory, live transcription/extraction/synthesis credentials and
the frontend production build. The harness creates accounts and resets inventory.
It rejects remote hosts. Live provider calls incur usage.

Install backend dependencies and frontend dependencies as described in the project
README. Generate the audio fixtures with the existing fixture tools if absent.
Use Node with Playwright Core and an installed Edge browser, or set
PLAYWRIGHT_CHANNEL to chromium after installing Chromium with Playwright.

From the repository root, with the isolated server running on port 8250, run

```powershell
$env:DEMO_URL = 'http://127.0.0.1:8250'
$env:LIVE_BASELINE_DIR = '.tmp/phase0-baseline-01'
$env:BENCHMARK_CONFIGURATION = 'baseline'
$env:ROUNDS = '10'
node scripts/benchmark_main_live.cjs
python scripts/report_main_live.py .tmp/phase0-baseline-01/samples.jsonl .tmp/phase0-baseline-01/summary.json
```

Each round tests a pause, an in-sentence correction and interruption followed by
a corrected read-back. Ten rounds produce 30 calls. Each call verifies expected
booking fields, explicit confirmation, inventory, microphone closeout and reconnect
receipt recovery without another reservation. Failures remain in JSONL and produce
a nonzero exit code. Use a fresh output directory for every invocation.

Compare identical fixtures, model and voice. Alternate baseline and candidate
batches until each configuration has at least 30 calls. Record commit, model,
voice, endpoint settings and provider settings alongside each result without keys.
The configuration label is stored on every call. Round one is labeled cold and
subsequent rounds warm. This indicates run order and does not prove provider cache
state. Restart the isolated server before each batch for comparable startup state.

The reporter separates verified read-back from confirmation, reports median and
nearest-rank p95 including slow outliers, and excludes interrupted replies from
completed-reply timing. It also reports failures, stage timings, audio send and
finalization tails, playback gaps and interruption estimates. Do not use filler
onset as a substitute for verified detail onset. Stage medians need not sum to the
overall median. Partial latency from failed calls remains visible.

Raw artifacts contain transcripts and browser events. Keep them local and review
before sharing. Browser/audio-clock estimates do not establish acoustic latency or
perceptual quality. The target is under 1.5 seconds median verified read-back.
This workflow measures progress toward that target.

Run the offline reporter checks with

```powershell
python -m unittest discover -s tests/benchmark -v
```

## Phase 2 deterministic correction comparison

Open the application with deterministic=1 to enable the single-field rules.
The default uses normal extraction. Rule attempts run only on the final transcript.
Explicit party-size and time phrases are supported. Bare numbers require a unique
requested field. Ambiguous numbers, negation, extra constraints, names, dates and
mixed corrections use normal extraction. Existing draft application and consent
validation handle the result in turn order.

Run node scripts/compare_deterministic.cjs with COMPARISON_DIR set to a fresh output
directory. Six rounds produce 30 calls per mode across pause, in-sentence correction,
ambiguous interruption, explicit party correction and explicit time correction.
Mode order reverses each round. Both modes retain fixed endpointing and use the
same providers and WAV fixtures. DETERMINISTIC=1 also enables the rules when running
scripts/benchmark_main_live.cjs directly.

The extra fixtures are in tests/fixtures/deterministic. Their README records the
spoken text and regeneration command. Rule hits and fallbacks appear as
extraction_timing messages in measured sessions. Include all fallback turns when
reporting overall extraction and response latency. Report the eligible corrections
separately so coverage does not hide misses. Reservation writes still require yes.

Generate aggregate statistics without transcripts using

```powershell
python scripts/report_deterministic.py .tmp/deterministic-comparison/samples.jsonl .tmp/deterministic-comparison/summary.json
```

Rule-attempt counts include original replies later interrupted, while completed
read-back statistics exclude those interrupted replies. Keep these denominators
separate when interpreting hit rates and model calls avoided.

For new runs, build the frontend, configure the provider environment and start

```powershell
python scripts/serve_live_benchmark.py --database .tmp/benchmark.sqlite3 --port 8250
```

This helper binds to loopback, runs migrations on the chosen benchmark database,
serves the production frontend and pins the mock restaurant calendar to the server
startup date. Pinning prevents an inventory row from changing dates when a long
run crosses midnight. Use a disposable database. This helper is for benchmarking;
it does not change the application deployment.

## Speculative speech feasibility

SPECULATION_PROBE=1 enables readiness measurement in scripts/benchmark_main_live.cjs.
PRECOMPUTE=1 enables the existing provisional draft path and DETERMINISTIC=1 enables
the existing single-field rules. The probe previews a read-back on copied draft
state, checks availability without writing inventory, and records whether the final
turn, base draft version, fields and exact read-back text match.

Deterministic interims qualify after two consistent revisions or 150 ms unchanged.
Provisional model results can also supply a complete candidate. A revision or
cancellation clears pending work. The probe never synthesizes speculative audio.

Run scripts/compare_speech_probe.cjs against scripts/serve_live_benchmark.py for
two alternating five-scenario rounds (20 calls total). Both modes retain fixed
endpointing, PRECOMPUTE=1 and DETERMINISTIC=1. The fixed mode uses preconnected
ordinary synthesis; the probe mode adds readiness measurement only. This is a
feasibility comparison, not a buffered-synthesis performance claim.

Process samples.jsonl with scripts/report_speech_probe.py. Its optimistic hidden
startup bound is min(matching overlap, measured ordinary first-audio startup),
including zero for misses. This ignores extra connection and scheduling costs
and must not be presented as an achieved speedup. Defer buffering if usable
overlap is absent. Speculative generation requires a separate safety-checked
implementation once a positive readiness window is established.
