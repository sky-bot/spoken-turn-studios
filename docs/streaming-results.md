# Streaming voice measurements

The [49-second demo](hands-free-demo.mp4) shows the caller interrupting the agent, changing a party of four to six and recovering a saved booking. The [trace](hands-free-trace.json) contains the inventory snapshots and matching reservation IDs. The caller is synthetic. The captions use the demo inventory API and the audio comes from the scheduled browser buffers.

## What delayed the answer to yes?

In the two streaming confirmations, final transcription and the first synthesized buffer each cost about a second. The in-memory booking operation took 0.035 ms for Push-to-talk and 0.049 ms for Hands-free. Extraction did not run. This says little about the cost of a real restaurant API.

| Mode | Scenario | End of turn | Final transcript wait | Extraction | First audio | Full synthesis | Browser | Last word to playback |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Push-to-talk | Follow-up | 106 | 1,072 | 3,974 | 1,012 | 2,310 | 47 | 6,234 |
| Hands-free | Follow-up | 1,020 | 925 | 5,506 | 1,013 | 2,409 | 46 | 8,523 |
| Push-to-talk | Correction | 142 | 304 | 4,470 | 971 | 4,619 | 47 | 5,972 |
| Hands-free | Correction | 909 | 276 | 2,604 | 897 | 4,690 | 49 | 4,770 |
| Push-to-talk | Confirmation | 107 | 909 | — | 984 | 3,129 | 52 | 2,086 |
| Hands-free | Confirmation | 999 | 848 | — | 925 | 4,369 | 44 | 2,832 |

All values are milliseconds. Each row is one successful run. First audio and full synthesis overlap. The browser column starts at the first incoming audio packet. The total includes transport and scheduling. See [raw browser samples](streaming-samples.json) and [measurement definitions](booking-latency.md).

The [earlier pilot](booking-latency-baseline.md) measured median confirmation delays of 6.27 s and 7.40 s respectively over three confirmations per mode. The new run is a smoke test. It cannot establish a new median or p95 per scenario. Extraction still dominated all four requests that changed a draft.

The Edge harness played the same synthesized caller fixtures on Windows through the AudioWorklet. It waited 1.3 s for microphone startup after an earlier trial returned zero bytes. Follow-ups and corrections were first turns. Corrections used clean speech without the fan. Confirmations followed a full read-back. Deepgram Nova-3 streamed from the first PCM packet, with a WAV retry available. Ollama ran qwen3:4b-instruct locally. Deepgram Aura-2 Thalia returned raw 24 kHz PCM. Page reloads during the run produced Windows socket reset warnings. All six trials produced playback samples.

The detector waits 1,000 ms for short requests and 900 ms after three seconds of speech span. At 16 and 48 kHz the pause and correction fixtures each produced one turn. Fan and silence produced none. The live interruption check preserved the date, name and time. The recognizer rendered “for four” as “four four” in the demo and the extractor still returned four. The virtual microphone does not test acoustic echo from speakers.

## Warm voice comparison

| Voice | Median onset | p95 onset | What I heard |
| --- | ---: | ---: | --- |
| [Piper Lessac medium](voices/piper.wav) | 230 ms | 246 ms | Brisk delivery. The date sounded like “December fourteen.” The name was clear. |
| [Deepgram Aura-2 Thalia](voices/deepgram.wav) | 384 ms | 428 ms | “December fourteenth” and distinct pauses before the time, party size and name. |
| [Kokoro English v0.19, speaker 0](voices/kokoro.wav) | 2,290 ms | 2,458 ms | “December fourteen” with a smooth transition into the year. The time and name were clear. |

The phrase was “Monday, December 14, 2026 at 7 PM for 6 guests, under Priya.” All three preserved the time, guest count and name in the linked samples. Piper was fastest. Deepgram remains the demo default for its phrasing and existing integration. The local engines were benchmarked separately.

Each engine ran once to warm up, then 20 times sequentially on the same Windows machine. The [raw results](voices/onsets.json) include the excluded warm-up at index zero. Median uses the middle pair. Nearest-rank p95 is the 19th sorted measurement. Ollama held qwen3:4b-instruct on CPU without concurrent extraction. Local inference used Sherpa-ONNX 1.12.26 with three CPU threads and one complete sentence per generation. Deepgram reused an HTTP client, streaming the first 80 ms of audio as available. The benchmark waited for each synthesis to finish before the next request.

A headless Edge page timed the request through the first scheduled 80 ms buffer using the Web Audio output clock with a silent sink. A Node process relayed the buffer from a warm Python worker. This isolates synthesis and scheduling from booking logic. It excludes microphone input, the application WebSocket, model startup and physical speaker delay. A reused connection and fixed phrase can favor lower timings than a real booking. The listening notes cover one sample per voice.
