# Booking response-time baseline for #29

Historical pilot recorded before GPT-5.4 mini became the UI default and before read-back interruption. Reservation-write timing was added later and is absent from these samples. See the [measurement guide](../../docs/booking-latency.md) for current instrumentation and replay steps.

Measured with fixed synthesized speech in headless Microsoft Edge 158 on Windows. A virtual Web Audio input fed the real AudioWorklet. The local FastAPI server used Deepgram Nova-3, Ollama qwen3:4b-instruct, and Deepgram aura-2-thalia-en. The build included the Hands-free detector in PR #34. Calls ran sequentially with a fresh page before each trial. Push-to-talk released 100 ms after the fixture’s last speech sample; Hands-free used its automatic end-of-turn detector. The correction clip uses the original speech with the synthetic fan track removed. Confirmation was measured after a draft and read-back.

30 completed samples, 2 failed or excluded trial attempts after the harness was corrected. Playback timing sources: output (30).

Times are seconds. p95 uses nearest rank. Small sample sizes make p95 sensitive to the slowest turn. The playback timestamp is a browser estimate; this run did not measure speaker output. Later-turn pools include confirmation; first-turn pools include follow-up and correction.

## Last word to playback

| Mode | Turn position | n | Median (s) | p95 (s) |
| --- | --- | ---: | ---: | ---: |
| Push-to-talk | All observed | 15 | 9.883 | 21.065 |
| Push-to-talk | First after refresh | 6 | 9.778 | 21.065 |
| Push-to-talk | Later | 9 | 11.338 | 16.349 |
| Hands-free | All observed | 15 | 12.262 | 17.054 |
| Hands-free | First after refresh | 6 | 12.080 | 16.757 |
| Hands-free | Later | 9 | 13.163 | 17.054 |

## By scenario and stage

| Mode | Scenario | Turn position | Stage | n | Median (s) | p95 (s) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| Push-to-talk | follow-up | First after refresh | Last word to playback | 3 | 8.725 | 11.417 |
| Push-to-talk | follow-up | First after refresh | End of turn | 3 | 0.062 | 0.107 |
| Push-to-talk | follow-up | First after refresh | Transcription | 3 | 1.463 | 1.683 |
| Push-to-talk | follow-up | First after refresh | Extraction | 3 | 3.819 | 6.465 |
| Push-to-talk | follow-up | First after refresh | Synthesis | 3 | 3.359 | 3.570 |
| Push-to-talk | follow-up | First after refresh | Audio arrival to playback | 3 | 0.097 | 0.101 |
| Push-to-talk | follow-up | Later | Last word to playback | 3 | 11.338 | 15.724 |
| Push-to-talk | follow-up | Later | End of turn | 3 | 0.122 | 0.123 |
| Push-to-talk | follow-up | Later | Transcription | 3 | 2.956 | 4.228 |
| Push-to-talk | follow-up | Later | Extraction | 3 | 4.756 | 8.818 |
| Push-to-talk | follow-up | Later | Synthesis | 3 | 2.412 | 3.417 |
| Push-to-talk | follow-up | Later | Audio arrival to playback | 3 | 0.086 | 0.092 |
| Push-to-talk | correction | First after refresh | Last word to playback | 3 | 9.883 | 21.065 |
| Push-to-talk | correction | First after refresh | End of turn | 3 | 0.086 | 0.141 |
| Push-to-talk | correction | First after refresh | Transcription | 3 | 2.606 | 8.749 |
| Push-to-talk | correction | First after refresh | Extraction | 3 | 3.321 | 6.009 |
| Push-to-talk | correction | First after refresh | Synthesis | 3 | 3.617 | 6.008 |
| Push-to-talk | correction | First after refresh | Audio arrival to playback | 3 | 0.112 | 0.126 |
| Push-to-talk | correction | Later | Last word to playback | 3 | 14.401 | 16.349 |
| Push-to-talk | correction | Later | End of turn | 3 | 0.133 | 0.140 |
| Push-to-talk | correction | Later | Transcription | 3 | 2.398 | 2.954 |
| Push-to-talk | correction | Later | Extraction | 3 | 7.996 | 8.429 |
| Push-to-talk | correction | Later | Synthesis | 3 | 5.060 | 5.559 |
| Push-to-talk | correction | Later | Audio arrival to playback | 3 | 0.113 | 0.117 |
| Push-to-talk | confirmation | Later | Last word to playback | 3 | 6.268 | 7.740 |
| Push-to-talk | confirmation | Later | End of turn | 3 | 0.106 | 0.115 |
| Push-to-talk | confirmation | Later | Transcription | 3 | 2.573 | 2.847 |
| Push-to-talk | confirmation | Later | Extraction | 0 | — | — |
| Push-to-talk | confirmation | Later | Synthesis | 3 | 4.644 | 4.664 |
| Push-to-talk | confirmation | Later | Audio arrival to playback | 3 | 0.113 | 0.149 |
| Hands-free | follow-up | First after refresh | Last word to playback | 3 | 11.899 | 13.642 |
| Hands-free | follow-up | First after refresh | End of turn | 3 | 1.019 | 1.060 |
| Hands-free | follow-up | First after refresh | Transcription | 3 | 1.901 | 3.841 |
| Hands-free | follow-up | First after refresh | Extraction | 3 | 3.705 | 7.738 |
| Hands-free | follow-up | First after refresh | Synthesis | 3 | 3.290 | 3.307 |
| Hands-free | follow-up | First after refresh | Audio arrival to playback | 3 | 0.089 | 0.091 |
| Hands-free | follow-up | Later | Last word to playback | 3 | 16.354 | 16.674 |
| Hands-free | follow-up | Later | End of turn | 3 | 1.019 | 1.020 |
| Hands-free | follow-up | Later | Transcription | 3 | 1.795 | 3.483 |
| Hands-free | follow-up | Later | Extraction | 3 | 8.652 | 9.549 |
| Hands-free | follow-up | Later | Synthesis | 3 | 3.572 | 3.858 |
| Hands-free | follow-up | Later | Audio arrival to playback | 3 | 0.094 | 0.107 |
| Hands-free | correction | First after refresh | Last word to playback | 3 | 12.262 | 16.757 |
| Hands-free | correction | First after refresh | End of turn | 3 | 1.010 | 1.019 |
| Hands-free | correction | First after refresh | Transcription | 3 | 2.311 | 3.583 |
| Hands-free | correction | First after refresh | Extraction | 3 | 3.666 | 7.010 |
| Hands-free | correction | First after refresh | Synthesis | 3 | 4.928 | 5.122 |
| Hands-free | correction | First after refresh | Audio arrival to playback | 3 | 0.105 | 0.121 |
| Hands-free | correction | Later | Last word to playback | 3 | 16.374 | 17.054 |
| Hands-free | correction | Later | End of turn | 3 | 1.019 | 1.019 |
| Hands-free | correction | Later | Transcription | 3 | 2.655 | 2.657 |
| Hands-free | correction | Later | Extraction | 3 | 7.438 | 8.247 |
| Hands-free | correction | Later | Synthesis | 3 | 5.062 | 5.077 |
| Hands-free | correction | Later | Audio arrival to playback | 3 | 0.108 | 0.116 |
| Hands-free | confirmation | Later | Last word to playback | 3 | 7.403 | 7.961 |
| Hands-free | confirmation | Later | End of turn | 3 | 0.999 | 1.010 |
| Hands-free | confirmation | Later | Transcription | 3 | 1.682 | 2.474 |
| Hands-free | confirmation | Later | Extraction | 0 | — | — |
| Hands-free | confirmation | Later | Synthesis | 3 | 4.777 | 5.137 |
| Hands-free | confirmation | Later | Audio arrival to playback | 3 | 0.122 | 0.127 |

## Failed trials

- Round 4, hands-free, correction, first: TimeoutError: page.waitForFunction: Timeout 26000ms exceeded.
- Round 4, hands-free, correction, later: TimeoutError: page.waitForFunction: Timeout 26000ms exceeded.
