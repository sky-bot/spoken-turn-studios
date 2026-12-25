# Spoken lead experiment (#47)

Enable with ?lead=1. The agent prepares a fixed phrase in the configured voice and plays it at most once per call after recognizing a named booking. No reservation details or claims of success are in the phrase. It skips the lead when audio is unavailable. The first request per backend instance uses extra synthesis. Further calls reuse only the fixed clip.

[Raw samples](lead.ndjson) and [control procedure](preconnect.md). Eight fresh browser calls per completed condition. Use npm run benchmark:voice on this branch. Time from last word to estimated browser playback, milliseconds.

| Condition | First audio median / max | Verified read-back median / max |
|---|---:|---:|
| #53 with experiments disabled |4115 / 4691|4115 / 4691|
| Preconnect |3278 / 3714|3278 / 3714|
| Preconnect and lead |1612 / 1692|3412 / 3491|

The combined run completed 8/8. All read-backs contained four guests under Priya. The preconnection group had an additional timeout. The lead starts earlier but details arrived 134 ms later at the median than preconnection alone. The scheduled gap after the PCM clip was under 1 ms across these samples. This excludes silence in the audio and is not a listening test. Sequential groups are small. Leave opt-in pending listening and broader live correction checks.
