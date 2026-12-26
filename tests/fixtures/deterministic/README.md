# Deterministic correction fixtures

These synthetic speech fixtures were generated with the application's configured
Deepgram Aura-2 voice for the Phase 2 live benchmark.

| File | Spoken text |
|---|---|
| party.wav | Actually, make that six guests. |
| time.wav | Actually, change the time to eight PM. |

Both are mono 24 kHz PCM WAV with 250 ms leading silence and 1.5 seconds trailing
silence. Generate replacements with python scripts/generate_deterministic_fixtures.py
after configuring speech credentials. This invokes the live provider and incurs
usage. Reuse the checked-in bytes for matched comparisons.

The clips are played during the initial read-back. The browser harness checks
capture, cancellation, the corrected draft, fresh confirmation and receipt recovery.
