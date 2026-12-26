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
