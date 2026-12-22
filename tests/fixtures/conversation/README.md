# Conversation audio fixtures

interrupt.wav is the existing synthetic correction fixture from the earlier streaming voice experiment, copied into this suite so it has no dependency on another worktree. It says, "Actually, make that six." It is injected into the browser microphone while a scripted read-back is playing.

The pause and in-sentence correction clips are reused from ../hands-free/. The spoken yes is reused from ../latency/confirmation.wav. Their expected transcripts and draft fields are defined in ../../conversation/scenarios.json.

These prerecorded clips exercise browser capture and turn detection. The regression server supplies known transcripts and booking updates, so the suite does not evaluate speech recognition or model extraction quality.
