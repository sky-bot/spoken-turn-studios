# Spoken Turn Studios

A voice-first platform for building, testing, and tracing real-time AI agents.

## Run locally

You’ll need Python 3.14, Node.js 24 with npm, and a browser with microphone access. The commands below use PowerShell and start from the repository root.

### Backend

```powershell
Set-Location .\backend
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

If you already have `backend/.venv`, skip the virtual environment creation command. Check [the health endpoint](http://127.0.0.1:8000/health) for `{"status":"ok"}`. The audio WebSocket listens at `ws://127.0.0.1:8000/ws`. Local development requires no database or provider credentials.

For a valid turn, the WebSocket sends the `turn_ended` acknowledgement followed by one binary WAV message. A byte-count mismatch returns an error and discards the recording.

### Frontend

In a second terminal at the repository root:

```powershell
Set-Location .\front-end
npm ci
npm run dev
```

Open the URL Vite prints, normally [http://127.0.0.1:5173/](http://127.0.0.1:5173/). The console connects to the backend automatically. For a different WebSocket endpoint, set `VITE_BACKEND_WS_URL` in `front-end/.env.local` and restart Vite. Use a secure WebSocket when serving the console over HTTPS.

To check the microphone, select **Enable microphone**, allow access, and speak. The input meter should move. With the backend connected, hold **Push to talk** (or focus it and hold Space), say “Friday at seven … for four, under Priya,” then release. The console shows how many PCM bytes the server acknowledged. Playback in the console comes in FE-06. Select **Disable microphone** to release the device.

To check connection recovery, stop the backend, wait for the console to show the disconnect, then restart the backend and select **Reconnect**.

## Run tests

- Frontend, from `front-end` after `npm ci`: `npm test`. The tests mock the WebSocket and microphone.
- Backend, from the repository root: install the test dependencies with `.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt`, then run `.\backend\.venv\Scripts\python.exe -m pytest -q`. The WebSocket tests decode the returned WAV and compare its PCM bytes with the input.
- Frontend type check and production build, from `front-end`: `npm run build`.
