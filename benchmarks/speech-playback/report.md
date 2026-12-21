# Live streamed-speech playback comparison

The candidate removed measured scheduling gaps over 5 ms in this small pilot. It adds a modest delay before playback to build a reserve.

| Mode | Replies | Chunks | Gaps >5 ms | Total gap ms | Largest gap ms | Median onset ms | p95 onset ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline | 6 | 1228 | 6 | 397.3 | 120.0 | 42.1 | 43.6 |
| candidate | 6 | 1380 | 0 | 0 | 0.0 | 199.3 | 206.1 |

The player collects 160 ms of decoded PCM and schedules the first source 160 ms ahead. Later chunks start exactly at the previous chunk end. The old implementation scheduled every new chunk at least 40 ms ahead of the current clock, which could insert silence even if audio remained queued. The reserve and initial headroom bridge the observed delayed second provider burst. A completed short reply bypasses the reserve and uses 40 ms of headroom. If a longer stream starves, it refills before continuing.

## End-to-end response timing

| Mode | Reply | n | Median last word to playback ms |
|---|---|---:|---:|
| baseline | readback | 3 | 3632.0 |
| baseline | confirmation | 3 | 2838.0 |
| candidate | readback | 3 | 4141.4 |
| candidate | confirmation | 3 | 2962.8 |

Response timing includes turn detection, transcription, extraction, synthesis and playback. Independent provider requests vary between calls. This change targets speech continuity and does not reduce model latency. Onset in the first table is the first received PCM packet to scheduled browser playback, rather than physical speaker output.

## Method and limits

The baseline was a88f9a3. The candidate is the source in this PR. Three complete booking calls per implementation produced six spoken replies each. Conditions alternated baseline, candidate, candidate, baseline, baseline, candidate. Each call used a fresh account and browser context against isolated mock inventory. The first reply was the read-back and the second was confirmation on the same call. Hands-free used the pause.wav and confirmation.wav fixtures, GPT-5.4 mini and live Deepgram, with speech preconnect. Speculation, adaptive endpoints and spoken leads were disabled.

The Edge browser used a real AudioContext with prerecorded microphone input. The harness recorded exact source.start times, durations and incoming PCM arrival timestamps. It did not take screenshots or record audio during the benchmark. The retained demo layout was identical for both conditions. It checked correct booking details, one reservation commit, the expected inventory change and Call ended. All six calls passed without retry.

A gap is the scheduled silence between consecutive PCM sources within one reply, excluding pauses already present in the speech samples and time between replies. All received PCM durations matched scheduled durations within one sample. There were no scheduled overlaps. Values below 5 ms are excluded from the gap count. p95 uses nearest rank and equals the maximum with six samples. This pilot establishes a scheduling improvement, without ruling out later network stalls or audible provider hiss. No perceptual listening assessment was available.

48 frontend tests passed, including continuous PCM decoding, the delayed second burst, short replies, stopping buffered speech, starvation recovery and read-back interruption. The production build passed.

## Reproduce

Start baseline and candidate backend processes serving their respective production frontend builds on different ports. Configure live OpenAI and Deepgram credentials and separate disposable databases. Use the same model and voice.

From the repository root, set NODE_PATH to the absolute front-end/node_modules directory. Set PLAYBACK_OUT to an absolute JSONL output path, PLAYBACK_CONDITION to baseline or candidate, and DEMO_CAPTURE_DIR to a disposable artifact directory. Run node scripts/benchmark_speech_playback.cjs followed by the server port, alternating conditions. The script creates one mock reservation per call, so reset inventory or use a fresh database before capacity runs out.

Run python scripts/report_speech_playback.py benchmarks/speech-playback/live-samples.jsonl to regenerate the table. live-samples.jsonl contains packet and scheduling timing data with no speech audio or API keys. summary.json contains per-reply measurements.
