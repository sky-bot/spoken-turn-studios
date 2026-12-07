import asyncio
import base64
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from accounts import configured_frontend_origin, current_account, origin_allowed, router as accounts_router
from audio_turn import AudioTurnSession, CompletedTurn
from booking_confirmation import BookingConfirmation, BookingReadback, confirmation_decision
from booking_draft import (
    BookingDraftSession, BookingExtractionError, BookingExtractor, BookingField, configured_booking_extractor,
)
from database import configured_sessions
from speech_synthesis import SpeechSynthesizer, SynthesisError, configured_synthesizer
from transcription import Transcriber, TranscriptionError, configured_transcriber
from wav_encoder import encode_wav


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with (
        configured_transcriber() as transcriber,
        configured_booking_extractor() as booking_extractor,
        configured_synthesizer() as synthesizer,
    ):
        app.state.transcriber = transcriber
        app.state.booking_extractor = booking_extractor
        app.state.synthesizer = synthesizer
        app.state.frontend_origin = configured_frontend_origin()
        with configured_sessions() as account_sessions:
            app.state.account_sessions = account_sessions
            yield


app = FastAPI(lifespan=lifespan)
app.include_router(accounts_router)

BOOKING_QUESTIONS: dict[BookingField, str] = {
    "date": "What day would you like to book for?",
    "time": "What time would you like? Please include A.M. or P.M.",
    "party_size": "How many guests will be in your party?",
    "guest_name": "What name should I put on the booking?",
}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket) -> None:
    async def signed_in() -> bool:
        return await asyncio.to_thread(current_account, websocket) is not None

    if not origin_allowed(websocket) or not await signed_in():
        await websocket.close(code=1008)
        return
    await websocket.accept()
    session = AudioTurnSession()
    draft_session = BookingDraftSession()
    confirmation = BookingConfirmation()
    transcriber: Transcriber | None = websocket.app.state.transcriber
    booking_extractor: BookingExtractor | None = websocket.app.state.booking_extractor
    synthesizer: SpeechSynthesizer | None = getattr(websocket.app.state, "synthesizer", None)
    send_lock = asyncio.Lock()
    pending: set[asyncio.Task[None]] = set()
    previous_draft_turn: asyncio.Task[None] | None = None
    readback_at_start: BookingReadback | None = None
    requested_field: BookingField | None = None
    requested_field_at_start: BookingField | None = None
    latest_turn_id: str | None = None
    speech_task: asyncio.Task[None] | None = None

    async def send_booking_audio(
        provider: SpeechSynthesizer, event_type: str, turn_id: str, version: int, text: str
    ) -> None:
        try:
            async with asyncio.timeout(10):
                audio = await provider.synthesize_mp3(text)
            result = {"type": f"{event_type}_audio", "mp3_base64": base64.b64encode(audio).decode("ascii")}
        except (SynthesisError, TimeoutError):
            result = {"type": f"{event_type}_audio_error"}

        async with send_lock:
            if latest_turn_id == turn_id and await signed_in():
                try:
                    await websocket.send_json({**result, "turn_id": turn_id, "draft_version": version})
                except WebSocketDisconnect:
                    return

    async def send_booking_response(event_type: str, turn_id: str, version: int, text: str, **details: str) -> None:
        nonlocal speech_task
        await websocket.send_json({
            "type": event_type, "turn_id": turn_id, "draft_version": version, "text": text, **details,
        })
        if synthesizer is not None and latest_turn_id == turn_id:
            speech_task = asyncio.create_task(send_booking_audio(synthesizer, event_type, turn_id, version, text))
            pending.add(speech_task)
            speech_task.add_done_callback(pending.discard)

    async def send_booking_draft(
        extractor: BookingExtractor,
        turn_id: str,
        transcript: str,
        previous_turn: asyncio.Task[None] | None,
        turn_readback: BookingReadback | None,
        turn_requested_field: BookingField | None,
    ):
        nonlocal requested_field
        if not transcript.strip():
            if previous_turn is not None:
                await previous_turn
            return

        decision = confirmation_decision(transcript)
        update = None
        if decision is None:
            try:
                async with asyncio.timeout(30):
                    update = await extractor.extract(transcript, turn_requested_field)
            except (BookingExtractionError, TimeoutError):
                pass

        # Provider requests can overlap. Draft changes follow the order of completed turns.
        if previous_turn is not None:
            await previous_turn

        async with send_lock:
            if not await signed_in():
                return
            if decision is None:
                confirmation.pending = None
                if update is None:
                    await websocket.send_json({
                        "type": "booking_draft_error", "turn_id": turn_id, "code": "booking_extraction_failed",
                    })
                    return
                draft_session.apply(update, transcript)

            version = draft_session.version
            answered = decision is not None and confirmation.answer(turn_readback, version, decision)
            fields = draft_session.draft.model_dump()
            missing = [field for field in BOOKING_QUESTIONS if fields[field] is None]
            await websocket.send_json({
                "type": "booking_draft",
                "turn_id": turn_id,
                "draft": fields,
                "missing_fields": missing,
                "draft_version": version,
            })
            if answered and decision is not None:
                text = (
                    "Thank you. I've confirmed your booking details."
                    if decision == "confirmed" else "What booking detail would you like to change?"
                )
                await send_booking_response("booking_confirmation", turn_id, version, text, status=decision)
                return

            if missing:
                if latest_turn_id == turn_id:
                    requested_field = missing[0]
                    await send_booking_response(
                        "booking_question", turn_id, version, BOOKING_QUESTIONS[requested_field], field=requested_field,
                    )
                return

            requested_field = None
            readback = confirmation.offer(draft_session.draft, version)
            if readback is not None:
                await send_booking_response("booking_readback", turn_id, readback.version, readback.text)

    async def send_transcript(
        provider: Transcriber,
        turn_id: str,
        wav: bytes,
        has_samples: bool,
        previous_turn: asyncio.Task[None] | None,
        turn_readback: BookingReadback | None,
        turn_requested_field: BookingField | None,
    ):
        started = time.perf_counter()
        text = ""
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
                if not await signed_in():
                    return
                await websocket.send_json(result)
            if booking_extractor is not None:
                await send_booking_draft(booking_extractor, turn_id, text, previous_turn, turn_readback, turn_requested_field)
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
                if not await signed_in():
                    async with send_lock:
                        await websocket.close(code=1008)
                    return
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
                        send_transcript(
                            transcriber, response.turn_id, wav, bool(response.pcm),
                            previous_draft_turn, readback_at_start, requested_field_at_start,
                        )
                    )
                    if booking_extractor is not None:
                        previous_draft_turn = task
                    pending.add(task)
                    task.add_done_callback(pending.discard)
            elif response is not None:
                async with send_lock:
                    if response["type"] == "turn_started":
                        readback_at_start = confirmation.pending
                        requested_field_at_start = requested_field
                        latest_turn_id = response["turn_id"]
                        if speech_task is not None:
                            speech_task.cancel()
                    await websocket.send_json(response)
    except WebSocketDisconnect:
        return
    finally:
        tasks = tuple(pending)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
