# Speech connection reuse (#48)

Same [two-turn procedure and baseline](tail.md), repeated with reuse on Windows Edge. [Raw measurements](reuse.ndjson). Values are median / nearest-rank p95 in milliseconds from 10 calls per condition. Both groups completed 20 turns without failure. Conditions ran sequentially so network variation can affect results.

| Metric | Per reply | Per call |
|---|---:|---:|
| First reply, last word to playback |4817 / 5181|4472 / 4811|
| Second reply, last word to playback |4061 / 4442|2797 / 3181|
| Second reply, synthesis to first PCM |1451 / 1515|302 / 337|
| All turns, transcription wait |702 / 1187|625 / 1064|
| All turns, last word to playback |4342 / 5061|3721 / 4563|

All ten second replies reused a flushed socket. Initial speech handshakes took 1031 / 1162 ms. First replies still connect on demand, so their difference should not be attributed to reuse. Each subgroup p95 is its maximum. The benchmark estimates browser playback and does not evaluate sound quality.

Keep transcription per turn for now. Its setup overlapped speech in this run and the second turn transcription wait was already 381 ms median at baseline. Continuous recognition would require new transcript boundaries and tests for words leaking across turns. The original 5.14 s wait remains unexplained.
