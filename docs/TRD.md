# Voice AI Platform | Technical requirements

**First release · Agreed design · Pre-implementation**

The [product requirements](PRD.md) define the caller experience and five release scenarios. This design starts with a modular Python monolith, a browser console, and mock restaurant inventory. The diagrams describe the intended implementation.

## 1. Booking authority

The model interprets speech and proposes updates. Python validates the working draft and generates the spoken read-back from its exact values. Only an affirmative response to the current read-back authorizes submission. The reservation service enforces rules and claims the slot atomically at creation time. A competing booking can take the slot after an availability check. In that case, offer an available alternative and await acceptance.

## 2. Audio learning milestone

Build the React console with a push-to-talk control, live input meter, and playback of the recording Python assembled. The meter verifies local input. Server-side playback exposes missing chunks and clipped first or last syllables. Learn this path before introducing Pipecat. Automatic endpoint detection follows for the release pause test.

## 3. Browser transport

Use a WebSocket to the FastAPI application across multiple turns. Send a start message with a turn ID and format, binary chunks in order, then an end message after capture has flushed its final chunk. If the connection drops before the end message, discard the incomplete turn from processing. On reconnect, prompt for repetition and use a fresh turn ID.

## 4. Audio representation

Stream mono 16-bit PCM and report the actual stream sample rate. For this format, received duration in seconds equals sample bytes divided by twice the sample rate. At 48 kHz, one second contains 96,000 sample bytes. This is a format calculation. Compare computed duration with recorded playback during the audio exercise.

## 5. Call session and draft

Keep the session and versioned booking draft in memory across WebSocket connections. An opaque session token lets the same open tab resume while the process is running and the session is unexpired. End call clears the session. An inactivity timeout releases abandoned sessions. Choose the timeout during implementation.

A completed turn can update the draft. An interrupted recording preserves previously collected fields. Validate date, time, party size, and name, then read them back with explicit labels. A plausible misinterpretation such as swapping seven o’clock and four guests can pass field validation, which makes the caller’s read-back essential.

## 6. Idempotent booking and reconnect

Assign one idempotency key to a confirmed booking attempt. Retries reuse that key. Couple the key check, capacity check, reservation creation, and recorded outcome in a single atomic service operation. Concurrent submissions with the same key must return the original result. A corrected and newly confirmed draft represents a new attempt.

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as Python session
    participant R as Reservation service
    B->>P: Confirm current read-back
    P->>R: Create reservation with attempt key
    R->>R: Claim slot and record result atomically
    R-->>P: Reservation ID
    Note over B,P: Connection drops before caller hears outcome
    B->>P: Resume same session
    P->>R: Retry if needed with same key
    R-->>P: Original reservation ID
    P-->>B: Deliver original confirmation
```

Verify both a disconnect after creation and concurrent duplicate requests. Assert one reservation and the same reservation ID. Process restart recovery is outside the in-memory session guarantee.

## 7. Developer console and timing

Show the working draft beside a per-call timeline. Correlate events by session, turn, draft version, and booking attempt as applicable. Expose transcript updates, draft changes, tool arguments and results, reconnects, request duration, and playback events. The browser reports playback start and end. A server send timestamp alone cannot establish when playback began.

For the latency baseline, use a common time base for caller speech end and browser playback onset. Label playback-start instrumentation as a proxy if actual audible output is unmeasured. Distinguish a pending acknowledgment from a final booking outcome.

## 8. Module boundaries

```mermaid
flowchart LR
    B[React developer console] <-->|WebSocket| V
    subgraph M[Python modular monolith]
        V[Voice platform and session]
        A[Restaurant receptionist]
        R[Mock reservation service]
        V <--> A
        V -->|Dispatch booking tool| R
        R -->|Availability or booking outcome| V
    end
    V <-->|Audio and transcripts| S[Speech recognition]
    V <-->|Inference| L[Ollama]
    V <-->|Text and audio| T[Speech synthesis]
```

The platform owns transport, audio, session lifecycle, provider calls, tool dispatch, and tracing. The receptionist owns the meaning of the draft, conversational rules, and confirmation flow. The reservation service owns inventory and applies the same configured booking limits at creation. Wire the modules directly. PostgreSQL, Redis, and a plugin registry are unnecessary for the initial milestone.

## 9. Streaming recognition and turn completion

```mermaid
flowchart TD
    A[Stream audio] --> B[Display transcript updates]
    A --> C[Capture ends and final audio arrives]
    A --> D[Recognizer finishes the entire turn]
    C --> G{Both complete?}
    D --> G
    G -->|Yes| H[Hand one completed turn to receptionist]
    H --> I[Validate proposed draft update]
```

A provider can finalize a phrase during a pause. Keep collecting phrases until the turn has ended and recognition is complete. Test “for four ... actually six” within one press. The draft updates once to six and no availability check runs for four.

## 10. Spoken responses

Begin booking as soon as the caller confirms. If the request remains pending after a brief configurable pause, speak a fixed acknowledgment. About one second is an initial tuning assumption. If the result arrives earlier, skip the acknowledgment. If playback has started, queue the outcome behind it. Speak a successful confirmation from the returned reservation details. A technical failure or uncertain outcome must never produce a success announcement.

## 11. Replaceable providers and evidence

Plan for Deepgram streaming recognition and Ollama inference. The demo uses Deepgram Aura-2's REST API for read-back synthesis and plays the complete MP3 in the browser. Keep provider-specific messages and completion semantics inside adapters. Use test fakes to exercise turn timing and failures deterministically. To evaluate an actual replacement recognizer, replay common audio samples and compare output with reference transcripts. Verify current provider documentation before implementing each integration.

**Development environment.** Windows 11, Intel i7-1370P, 32 GB RAM, Intel Iris Xe integrated graphics. Use `http://127.0.0.1:11434` for local Ollama requests. Python, FastAPI, AsyncIO, React, and Pytest are the proposed implementation stack. Docker and Pipecat can be introduced at later milestones. Long-running scripts should show progress bars.

**Completed inference benchmark.** Benchmark V2 contained 222 scored inference requests according to the project record. The selected default is `qwen3:4b-instruct`. These are reported model measurements. End-to-end voice latency remains to be measured.

| Model | Score | Tool calling | Time to first token |
| --- | ---: | ---: | ---: |
| Qwen3 4B Instruct | 90.3 | 87.5% | 257 ms |
| Qwen3.5 4B | 89.2 | 100% | 1,462 ms |
| Ministral 3 8B | 85.6 | 75% | 347 ms |
| Qwen3.5 2B | 84.4 | 100% | 618 ms |
| Qwen3.5 9B | 81.3 | 75% | 2,720 ms |
| Qwen3 1.7B | 67.6 | 50% | 165 ms |
