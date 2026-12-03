import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from audio_turn import AudioTurnSession, CompletedTurn
from transcription import Transcriber, TranscriptionError, configured_transcriber
from wav_encoder import encode_wav


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with configured_transcriber() as transcriber:
        app.state.transcriber = transcriber
        yield


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket) -> None:
    await websocket.accept()
    session = AudioTurnSession()
    transcriber: Transcriber | None = websocket.app.state.transcriber
    send_lock = asyncio.Lock()
    pending: set[asyncio.Task[None]] = set()

    async def send_transcript(provider: Transcriber, turn_id: str, wav: bytes, has_samples: bool):
        started = time.perf_counter()
        result: dict[str, str | float]
        try:
            async with asyncio.timeout(10):
                text = await provider.transcribe(wav) if has_samples else ""
            result = {"type": "transcript", "turn_id": turn_id, "text": text}
        except (TranscriptionError, TimeoutError):
            result = {"type": "transcription_error", "turn_id": turn_id, "code": "transcription_failed"}
        if has_samples:
            result["transcription_request_ms"] = (time.perf_counter() - started) * 1000
            result["transcription_provider"] = provider.name

        try:
            async with send_lock:
                await websocket.send_json(result)
        except WebSocketDisconnect:
            return

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

            chunk = message.get("bytes")
            if chunk is not None:
                response = session.receive_pcm(chunk)
            else:
                response = session.receive_control(message["text"])

            if isinstance(response, CompletedTurn):
                encode_started = time.perf_counter()
                wav = encode_wav(response.pcm, response.sample_rate)
                wav_encode_ms = (time.perf_counter() - encode_started) * 1000
                async with send_lock:
                    await websocket.send_json({
                        "type": "turn_ended",
                        "turn_id": response.turn_id,
                        "received_bytes": len(response.pcm),
                        "wav_encode_ms": wav_encode_ms,
                    })
                    await websocket.send_bytes(wav)
                if transcriber is not None:
                    task = asyncio.create_task(
                        send_transcript(transcriber, response.turn_id, wav, bool(response.pcm))
                    )
                    pending.add(task)
                    task.add_done_callback(pending.discard)
            elif response is not None:
                async with send_lock:
                    await websocket.send_json(response)
    except WebSocketDisconnect:
        return
    finally:
        tasks = tuple(pending)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
