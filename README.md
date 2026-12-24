# Spoken Turn Studios

A voice-first platform for building, testing, and tracing real-time AI agents.

## Reviewer demo

[![Watch the hands-free booking demo](docs/hands-free-booking-demo.jpg)](docs/hands-free-booking-demo.mp4)

[Watch the 35-second booking demo with audio](docs/hands-free-booking-demo.mp4)

A caller books for four, checks the spoken read-back, and confirms with a yes. The agent saves one reservation, thanks the caller, and switches off the microphone. Recorded with a prerecorded caller, live Deepgram speech services, and GPT-5.4 mini. Response pauses are preserved.

[Demo recording details](docs/hands-free-booking-demo.md) · [Booking trace](docs/hands-free-booking-demo-trace.json)

[Watch the dropped-booking browser demo](docs/booking-recovery-demo.mp4) · [Inspect the example call trace](docs/booking-recovery-trace.json)

[Watch the earlier interruption-and-recovery recording](docs/hands-free-recovery-demo.mp4) · [Inspect its call trace](docs/hands-free-booking-trace.json) · [Run the recovery replay](#replay-the-dropped-booking) · [Read the latency baseline](benchmarks/booking-latency/pilot-report.md)

## Run locally

You’ll need Python 3.14, Node.js 24 with npm, and a browser with microphone access. The commands below use PowerShell and start from the repository root.

### Backend

```powershell
Set-Location .\backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

If you already have `backend/.venv`, skip the virtual environment creation command. Check [the health endpoint](http://127.0.0.1:8000/health) for `{"status":"ok"}`. The audio WebSocket listens at `ws://127.0.0.1:8000/ws` and requires a signed-in account session. Local audio recording and playback work without speech-provider credentials.

To enable transcription, copy `backend/.env.example` to `backend/.env` and fill in `DEEPGRAM_API_KEY`. FastAPI reads it at startup. A process environment variable of the same name takes precedence. If you already have the virtual environment, rerun the requirements install above before restarting FastAPI.

With a key configured, FastAPI sends the completed WAV to Deepgram and then sends a `transcript` JSON message on `/ws` with the same `turn_id` and a `text` field. If transcription fails, the agent asks the caller to repeat, keeps the booking draft, and leaves the recording available for playback. Playback also works without a key.

### Accounts

From `backend`, run the migration once after installing the requirements and again when the schema changes:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

With FastAPI running, open [the API console](http://127.0.0.1:8000/docs#/accounts) and try `POST /auth/signup` with a username, email, and password of 8 to 128 characters. Usernames and email addresses are case-insensitively unique. Account creation starts a session immediately. The backend stores password hashes and session token digests.

Use `POST /auth/login` with username and password, `GET /auth/me` to check the current account, and `POST /auth/logout` to end the session. When upgrading from a build that allowed duplicate usernames, the migration appends a suffix to later duplicate names while preserving their account IDs and passwords.

Set `FRONTEND_ORIGIN` to the URL users open in their browser. It defaults to `http://127.0.0.1:5173`. For hosted testing, use HTTPS and serve `/auth` and `/ws` on the same origin as the frontend so the browser can send its session cookie.

The default database is the ignored `backend/accounts.sqlite3` file. Set `DATABASE_URL` in the backend environment or `backend/.env` to use a different database. For a future PostgreSQL deployment, install the corresponding SQLAlchemy driver, set the PostgreSQL URL, run the same migrations, and copy any existing accounts separately so their IDs stay stable.

### Frontend

In a second terminal at the repository root:

```powershell
Set-Location .\front-end
npm ci
npm run dev
```

Open the URL Vite prints, normally [http://127.0.0.1:5173/](http://127.0.0.1:5173/). Click **Sign in to connect** to open the account dialog. Sign in with username and password, or choose **Create account** and enter a username, email, and password. After signing in, open **Account** to view your profile or the demo inventory. If the microphone is off, click **Push to talk** to request access, then press and hold it to record.

Vite proxies `/auth` and `/ws` to the backend on port `8000`. To point both at a different backend, set `VITE_BACKEND_PROXY_URL` in `front-end/.env.local` and restart Vite. If you change the frontend URL, set the backend's `FRONTEND_ORIGIN` to the same origin.

To check the microphone, select **Enable microphone**, allow access, and speak. The input meter should move. With the backend connected, hold **Push to talk** (or focus it and hold Space), say “Friday at seven … for four, under Priya,” then release. Select **Play recording** once it becomes available. Listen for the pause after “seven” and the final syllable of “Priya.” If Deepgram is configured, wait for **Transcript** and compare its text with the playback. The console keeps the latest WAV in browser memory until you refresh or close the page. Select **Disable microphone** to release the device.

If the console acknowledges the PCM byte count and playback stays unavailable, check that the running backend includes BE-04. In the browser’s Network panel, the incoming `turn_ended` message should be followed by a binary WAV on `/ws`.

**Turn timings** shows how long you held push-to-talk, the final audio flush, acknowledgement, WAV delivery, transcript wait, and transcript UI update. Release-to-transcript is measured through React's DOM update. Press-to-transcript includes speaking and pauses. WAV encoding and the transcription request are separate backend measurements that can overlap the browser timings. The request duration includes the provider round trip.

To replace the speech recognizer, implement the `Transcriber` interface in `backend/transcription.py` and update `configured_transcriber` to supply the new implementation. The WebSocket sends provider-neutral transcript events and includes `transcription_provider` and `transcription_request_ms` when it calls a provider.

### Booking draft extraction

With transcription enabled, run Ollama locally and make `qwen3:4b-instruct` available with `ollama pull qwen3:4b-instruct` if needed. FastAPI sends completed transcripts with reservation details to Ollama and handles standalone confirmations directly. You can override `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`) and `OLLAMA_MODEL` in the backend environment or `backend/.env`.

The **Booking model** selector also offers GPT-6 Luna, GPT-5.4 mini, and GPT-6.1 Terra for extracting booking details. Set `OPENAI_API_KEY` in the backend environment or ignored `backend/.env`, then restart FastAPI. The key stays on the server; the browser sends only the selected model name. Choose a model before enabling the microphone. Selecting a different model starts a fresh call. The selector shows current per-million-token input/output prices with a link to the provider's pricing page. Audio transcription and speech synthesis use their existing configuration.

The **Booking draft** panel shows the date, time, party size, and guest name. Say “Tomorrow at 7 p.m. for six under Priya,” then “Actually, make that four.” Wait for the updated read-back before saying “Yes.” A successful mock reservation has a reservation ID and an audible outcome.

In DevTools, `booking_draft` follows `transcript` on `/ws` and carries the same `turn_id`, the cumulative draft, and `draft_version`. The version starts at zero and increments when the draft changes. Updates are applied in spoken order even if providers finish out of order. If Ollama is unavailable, the server sends `booking_draft_error` and preserves the existing draft.

The mock restaurant accepts bookings from today through 14 days from today, inclusive, in `RESTAURANT_TIMEZONE` (default `Asia/Kolkata`). Each date has room for five bookings and 20 guests. When a day cannot fit the whole party, the service finds the earliest later date that can and the agent asks for fresh consent. The backend distinguishes `booking_confirmation` (consent) from `booking_response` (outcome). An attempt can consume capacity only once.

#### Spoken read-back

Spoken read-back uses the same `DEEPGRAM_API_KEY` as transcription. The default voice is `aura-2-thalia-en`. To change it, set `DEEPGRAM_TTS_MODEL` in `backend/.env` and restart FastAPI. Set it to an empty value for text-only read-back. Deepgram receives the read-back text, including the guest name. The text appears immediately. With the microphone enabled, the console plays the MP3 through the active audio session when it arrives. The audio controls under **Booking read-back** let you replay it or start it manually if automatic playback is unavailable. Push-to-talk stops playback and cancels any pending audio request for the previous turn. The text remains available if synthesis is disabled or fails.

Try saying “Tomorrow.” The agent asks for the time, party size, and name in one response. Answer “Seven p.m. for four under Priya.” The receptionist keeps the date and reads back the completed draft. Say “Yes” to book and hear the confirmation and thank-you.

### Replay the dropped booking

Run the deterministic scenario from the repository root after installing the test dependencies. It needs no provider credentials.

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q -s backend/tests/test_audio_turn.py::test_replay_dropped_booking
```

The command prints the trace and checks that reconnect recovered the committed reservation ID and that only one reservation consumed capacity.

For the browser version, set `BOOKING_DEMO_DISCONNECT=1` in `backend/.env` and start the backend. Sign in, enable the microphone, and collect the complete read-back. Click **Simulate disconnect after booking**, then say “Yes.” After the connection drops, click **Reconnect** in the same tab. The console replays the booked outcome, shows the reservation ID, and displays the attempt in **Call trace**. If a connection drops mid-recording, reconnect and repeat the interrupted turn. Reconnect can resume a disconnected call for 30 minutes in the same tab and sign-in session while the backend stays running. Refreshing the page starts a new call and does not clear previously booked reservations.

Open **Account → Demo inventory → Reset demo reservations** to clear the shared mock bookings for the active window. Confirm the reset to see all dates return to five reservations and 20 guests. Reservations outside that window are preserved. Restarting the backend clears all mock bookings and call sessions.

The [response-time measurement guide](docs/booking-latency.md) includes repeatable clips, the browser timing method, and a report script. The [streaming comparison](benchmarks/streaming-voice/README.md) measures the current GPT-5.4 mini path against completed-file transcription and speech; the [30-turn pilot baseline](benchmarks/booking-latency/pilot-report.md) measured an earlier local Ollama configuration. Open the app with `?latency=1` to collect samples for the selected model.

## Run tests

- Frontend, from `front-end` after `npm ci`: `npm test`. The tests mock the WebSocket and microphone.
- Backend, from the repository root: install the test dependencies with `.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt`, then run `.\backend\.venv\Scripts\python.exe -m pytest -q`. The WebSocket tests decode the returned WAV and compare its PCM bytes with the input.
- Frontend type check and production build, from `front-end`: `npm run build`.


### Hands-free regression fixtures

The mono 16 kHz WAVs and expected results live in [tests/fixtures/hands-free](tests/fixtures/hands-free). The spoken fixtures use synthesized speech. Both contain an 850 ms pause between clauses. The correction is mixed with the same synthetic fan noise used in the noise-only fixture.

| Fixture | Expected result |
| --- | --- |
| `pause.wav` | One turn for tomorrow at 7 PM, four guests, under Priya |
| `correction.wav` | One turn with the party size corrected from six to four before submission |
| `fan.wav` | No turn during three seconds of fan noise with a brief transient |
| `silence.wav` | No turn during three seconds of silence |

Run both checks from the repository root with the frontend and backend test dependencies installed.

```powershell
npm --prefix front-end test -- src/pcmCapture.test.ts
.\backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_audio_turn.py -k hands_free_fixture
```

The frontend feeds the WAVs through the real AudioWorklet processor at 16 and 48 kHz and checks turn boundaries and PCM output. The backend checks that each speech fixture runs through the WebSocket once and produces the expected draft using deterministic transcription and extraction doubles. The checks require no provider credentials.

In the browser, enable **Hands-free**, wait for **Listening…**, and say “Tomorrow at seven p.m. … for four under Priya” with a brief pause at the ellipsis. On a fresh draft, try “Tomorrow at seven p.m. for six … actually, make that four, under Priya.” Each should produce one transcript and a draft for four. Leave the mic listening while you stay quiet with a steady fan running and check that no transcript appears. The detector allows one second of quiet before sending a turn.


## Conversation regression tests

The [conversation suite](tests/conversation/README.md) covers pauses, self-corrections, changes to booking details, read-back interruption, stale confirmation, duplicate yes and disconnect recovery. It runs without external API credentials. [Recorded test results](benchmarks/conversation-regression/report.md) distinguish browser checks from scripted provider behavior.

After installing dependencies and building the frontend, run:

```powershell
python -m pytest -q
npm run test:conversation --prefix front-end
```
