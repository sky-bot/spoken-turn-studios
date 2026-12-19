# Provisional extraction pilot

Use ?precompute=1 for GPT Hands-free calls. Add &adaptive=1 to combine with #52. The benchmark defaults to precompute alone, set ADAPTIVE=1 to combine. See [endpoint conditions](endpoint.md) and [raw trials](drafts.ndjson). Each condition has ten fresh browser calls using pause.wav, in two batches of five. Conditions ran sequentially. The browser estimates last word to first playback, not physical speaker output.

| Condition | Median ms | p95 ms | Early draft reused |
|---|---:|---:|---:|
| #51 |4093|4511|0|
| #52 endpoint |4385|4853|0|
| Both (verified) |3962|4523|0|
| Precompute alone before cap (solo) |3512|11651|7|
| Precompute alone with cap (bounded) |3812|6133|4|

No failed calls or wrong party/name read-backs in these experimental draft runs. This fixture does not establish live correction accuracy. The initial proposal experiment counted requests started after turn end. Its ten samples are retained but excluded from comparisons. Verified ran before the 1.5 s cap and had no speculative requests to cap. Shortening silence left less time for a complete interim transcript.

Solo used 11 extraction requests for 10 turns including one slow miss. Bounded used 10 (four early hits and six normal requests), so zero extra requests observed. A revision or timeout can still cost one additional request. Billing was not measured. Extraction timing covers remaining wait after transcription. Median remaining extraction fell from 1150 to 940 ms with the cap. One bounded transcription took 2617 ms. The p95 here is the maximum. Small samples and provider variability limit causal conclusions. Keep both options experimental.
