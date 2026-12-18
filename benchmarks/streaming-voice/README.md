# Live transcription and speech playback pilot

Measured on December 19, 2026, using headless Microsoft Edge on the same Windows laptop and network. Each run created a fresh account and page, selected GPT-5.4 mini, enabled Hands-free, and fed the same 5.38-second [pause fixture](../../tests/fixtures/hands-free/pause.wav) to the real browser AudioWorklet through a virtual microphone. Both branches used live Deepgram Nova-3 and Aura-2 Thalia. Main was `62864c5`; the streaming branch changed only the transcription and speech handoffs. Four completed runs per condition were collected sequentially. [Raw browser samples](raw.ndjson) contain stage timings, no credentials or caller recordings.

| Stage, median | Main: completed WAV and MP3 | Streaming branch |
| --- | ---: | ---: |
| Last word to browser playback | 10.52 s | **5.13 s** |
| End-of-turn detection | 1.01 s | 1.01 s |
| Deepgram wait after turn end | 2.47 s | 0.67 s |
| GPT-5.4 mini extraction | 1.54 s | 1.56 s |
| Speech generation to first playable audio | 5.00 s (complete MP3) | 1.68 s (first PCM chunk) |
| Audio arrival to browser playback | 0.17 s | 0.11 s |

Median playback onset improved **5.38 seconds, or 51%**. Individual main runs ranged from 9.44 to 12.00 seconds; streaming runs ranged from 4.56 to 5.43 seconds. Full streaming speech generation took 6.29 seconds median, but playback began before it finished. The browser timing uses its output clock estimate, not a microphone at the speaker.

An additional streaming smoke run took **9.74 seconds** because the live transcription wait spiked to **5.14 seconds**. This shows provider and network variability; the four-run comparison is a small pilot and does not establish p95. The smoke run also verified that the complete read-back played and Hands-free returned to Listening. A unit test checks that an incoming correction stops streamed audio.

## Repeat

Start the backend and frontend with the same provider credentials. On this Windows setup, run `npm ci` in `front-end`, then `npm run benchmark:voice` there. Set `DEMO_URL` to the frontend URL if it is not `http://127.0.0.1:5174/`. The script requires Microsoft Edge at its standard installation path and a configured Deepgram and OpenAI key. It creates a disposable local account and does not store either key. Set `BENCHMARK_OUT` to an absolute NDJSON path and `BENCHMARK_CONDITION` to a label to save a sample. Use the same fixture, machine, browser, and network for both branches.

The separate [provider benchmark](../../backend/benchmarks/streaming_voice.py) compares live versus completed-file Deepgram requests without the browser. It helped select WebSocket PCM speech: REST MP3 streaming often delivered its first chunk at the end of synthesis for this short read-back.
