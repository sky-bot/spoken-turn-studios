# Provisional extraction follow-up

Enable with ?precompute=1. Commas, trailing sentence punctuation, case and whitespace changes preserve a candidate. Lexical changes invalidate it. A 200 ms debounce avoids extracting transient revisions. One speculative provider call remains the per-turn limit. Final transcripts arriving during debounce use normal extraction immediately.

Miss reasons are emitted with latency instrumentation. This experiment retains the previous complete-answer eligibility rule. It excludes the changes in PRs #60 and #61.

Five focused tests cover invalidation, reuse, provider failure, narrow corrections and changed content. The full backend suite passed before the final fallback adjustment. The production frontend build passed.

The initial live pilot used Edge, the pause fixture, GPT-5.4 mini and live Deepgram. It ran the initial candidate with precompute toggled, immediate acknowledgement enabled and fixed endpoints. No speculative call started on the first two eligible runs. They took 4.12 s and 6.29 s to verified playback. Two controls took 7.16 s and 3.29 s. These results show provider variability and late eligibility, and establish no speed improvement. The final adjustment avoids a duplicate extraction when a final arrives during debounce. It has focused test coverage, with a fresh live benchmark still required.

The 500 ms remaining-extraction goal is unproven. Keep the feature opt-in and #56 open. The next experiment should measure when complete booking fields first become available in interims before expanding eligibility or request limits.
