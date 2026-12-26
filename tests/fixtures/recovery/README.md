# Recovery caller fixtures

These synthetic mono 24 kHz PCM WAV clips exercise the application's existing
clarification flow. Each has 250 ms leading and 1.5 seconds trailing silence.

| Clip | Spoken text |
|---|---|
| missing-date.wav | At seven PM for four guests under Priya. |
| ambiguous-time.wav | Tomorrow at seven for four guests under Priya. |
| date-answer.wav | Tomorrow. |
| time-answer.wav | Seven PM. |

Generated using the configured Deepgram Aura-2 speech voice. Regenerate with
python scripts/generate_recovery_fixtures.py after configuring speech credentials.
Generation incurs live provider usage. Reuse the checked-in bytes for comparisons.

The yes clip is reused from ../latency/confirmation.wav. The early-yes scenario
plays it before the date answer to verify that incomplete details cannot be
confirmed, then supplies the date and confirms the completed read-back.
