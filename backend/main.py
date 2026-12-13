import asyncio
import base64
import json
import logging
import time
from contextlib import aclosing, asynccontextmanager
from uuid import UUID

from starlette.websockets import WebSocketState

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from accounts import (
    SESSION_COOKIE, configured_frontend_origin, current_account, origin_allowed, router as accounts_router, token_hash,
)
from audio_turn import AudioTurnSession, CompletedTurn
from booking_confirmation import BookingReadback, confirmation_decision
from booking_draft import (
    BookingExtractionError, BookingExtractor, RequestedFields, configured_booking_extractor,
)
from booking_sessions import BookingCalls, configured_demo_disconnect
from database import configured_sessions
from demo_inventory import router as inventory_router
from reservations import configured_reservation_service
from speech_synthesis import SpeechSynthesizer, SynthesisError, configured_synthesizer
from transcription import TRANSCRIPTION_TIMEOUT_SECONDS, DeepgramTranscriber, LiveTranscript, Transcriber, TranscriptionError, configured_transcriber
from wav_encoder import encode_wav


logger = logging.getLogger('uvicorn.error')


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
        app.state.reservations = configured_reservation_service()
        app.state.booking_calls = BookingCalls()
        app.state.demo_disconnect = configured_demo_disconnect()
        with configured_sessions() as account_sessions:
            app.state.account_sessions = account_sessions
            yield


app = FastAPI(lifespan=lifespan)
app.include_router(accounts_router)
app.include_router(inventory_router)


def is_demo_disconnect_command(text: str) -> bool:
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        return False
    return isinstance(payload, dict) and payload.get("type") == "demo_disconnect_after_booking"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket, call_id: UUID | None = None) -> None:
    async def signed_in() -> bool:
        return await asyncio.to_thread(current_account, websocket) is not None

    if not origin_allowed(websocket) or not await signed_in():
        await websocket.close(code=1008)
        return
    await websocket.accept()
    session = AudioTurnSession()
    stream_audio = websocket.query_params.get("speech") == "pcm24"
    measure_latency = websocket.query_params.get("latency_timing") == "1"
    calls: BookingCalls = websocket.app.state.booking_calls
    call, resumed = calls.attach(token_hash(websocket.cookies[SESSION_COOKIE]), call_id, websocket.app.state.reservations)
    generation = call.generation
    booking = call.conversation
    demo_disconnect = websocket.app.state.demo_disconnect and call_id is not None
    transcriber: Transcriber | None = websocket.app.state.transcriber
    booking_extractor: BookingExtractor | None = websocket.app.state.booking_extractor
    synthesizer: SpeechSynthesizer | None = getattr(websocket.app.state, "synthesizer", None)
    send_lock = asyncio.Lock()
    pending: set[asyncio.Task[None]] = set()
    previous_draft_turn: asyncio.Task[None] | None = None
    readback_at_start: BookingReadback | None = None
    requested_field_at_start: RequestedFields | None = None
    latest_turn_id: str | None = None
    speech_task: asyncio.Task[None] | None = None
    live: LiveTranscript | None = None
    streams: set[asyncio.Task[str | None]] = set()

    async def can_send() -> bool:
        return await signed_in() and call.generation == generation

    async def send_trace() -> None:
        if call_id is not None and booking.trace:
            await websocket.send_json({"type": "booking_trace", "events": list(booking.trace)})

    async def send_booking_audio(
        provider: SpeechSynthesizer, event_type: str, turn_id: str, version: int, text: str
    ) -> None:
        started = time.perf_counter()
        try:
            async with asyncio.timeout(10):
                if stream_audio:
                    first = True
                    async with aclosing(provider.stream_pcm(text)) as stream:
                        async for chunk in stream:
                            packet = {
                                "type": f"{event_type}_audio_chunk", "turn_id": turn_id,
                                "draft_version": version, "pcm_base64": base64.b64encode(chunk).decode("ascii"),
                            }
                            if first and measure_latency:
                                packet["first_audio_ms"] = (time.perf_counter() - started) * 1000
                            first = False
                            async with send_lock:
                                if latest_turn_id != turn_id or not await can_send():
                                    return
                                await websocket.send_json(packet)
                    result = {"type": f"{event_type}_audio_end"}
                else:
                    audio = await provider.synthesize_mp3(text)
                    result = {"type": f"{event_type}_audio", "mp3_base64": base64.b64encode(audio).decode("ascii")}
        except WebSocketDisconnect:
            return
        except (SynthesisError, TimeoutError):
            result = {"type": f"{event_type}_audio_error"}

        if measure_latency:
            result["synthesis_ms"] = (time.perf_counter() - started) * 1000

        async with send_lock:
            if latest_turn_id == turn_id and await can_send():
                try:
                    await websocket.send_json({**result, "turn_id": turn_id, "draft_version": version})
                except WebSocketDisconnect:
                    return

    async def send_booking_response(event: dict, extraction_ms: float | None = None) -> None:
        nonlocal speech_task
        audio_pending = synthesizer is not None and latest_turn_id == event["turn_id"]
        response = {**event, "audio_pending": audio_pending}
        if measure_latency and extraction_ms is not None:
            response["extraction_ms"] = extraction_ms
        if measure_latency and event.get("status") == "booked" and not event.get("restored"):
            response["reservation_write_ms"] = booking.reservation_write_ms
        await websocket.send_json(response)
        if audio_pending:
            speech_task = asyncio.create_task(send_booking_audio(
                synthesizer, event["type"], event["turn_id"], event["draft_version"], event["text"],
            ))
            pending.add(speech_task)
            speech_task.add_done_callback(pending.discard)

    async def send_booking_draft(
        extractor: BookingExtractor,
        turn_id: str,
        transcript: str,
        previous_turn: asyncio.Task[None] | None,
        turn_readback: BookingReadback | None,
        turn_requested_field: RequestedFields | None,
    ):
        if not transcript.strip():
            if previous_turn is not None:
                await previous_turn
            return

        decision = confirmation_decision(transcript)
        update = None
        extraction_ms = None
        if decision is None:
            started = time.perf_counter()
            try:
                async with asyncio.timeout(30):
                    update = await extractor.extract(transcript, turn_requested_field)
            except (BookingExtractionError, TimeoutError):
                pass
            extraction_ms = (time.perf_counter() - started) * 1000

        # Provider requests can overlap. Draft changes follow the order of completed turns.
        if previous_turn is not None:
            await previous_turn

        async with send_lock:
            if not await can_send():
                return
            if booking.clear_if_reset() or (decision is None and update is None):
                call.last_response = None
                booking.requested_field = None
            events = booking.respond(turn_id, transcript, decision, update, turn_readback)
            response = next((event for event in events if "text" in event), None)
            if call.drop_next_booking or turn_readback is not None:
                logger.info(
                    "booking_confirmation turn=%s decision=%s readback_version=%s draft_version=%s "
                    "accepted=%s response_type=%s response_status=%s disconnect_armed=%s",
                    turn_id, decision or "unrecognized",
                    turn_readback.version if turn_readback else None, booking.draft.version,
                    any(event["type"] == "booking_confirmation" for event in events),
                    response["type"] if response else None, response.get("status") if response else None,
                    call.drop_next_booking,
                )
            if response and response["type"] == "booking_question" and latest_turn_id != turn_id:
                response = None
            if response:
                # Store the result before the first send. The connection may drop at any send.
                call.last_response = response
                booking.requested_field = response.get("field") or tuple(response.get("fields", ())) or None
                if response.get("status") == "booked" and call.drop_next_booking:
                    call.drop_next_booking = False
                    logger.info("booking_demo_drop turn=%s close_code=1012", turn_id)
                    await websocket.close(code=1012, reason="Demo disconnect after booking commit")
                    return
            for event in events:
                if "text" not in event:
                    await websocket.send_json(event)
            if response:
                await send_booking_response(response, extraction_ms)
            await send_trace()

    async def send_transcript(
        provider: Transcriber,
        turn_id: str,
        wav: bytes,
        has_samples: bool,
        previous_turn: asyncio.Task[None] | None,
        turn_readback: BookingReadback | None,
        turn_requested_field: RequestedFields | None,
        hands_free: bool,
        stream: LiveTranscript | None,
    ):
        started = time.perf_counter()
        text = ""
        result: dict[str, str | float]
        try:
            async with asyncio.timeout(TRANSCRIPTION_TIMEOUT_SECONDS):
                if stream and has_samples:
                    text = await stream.finish() or ""
                if has_samples and not text:
                    text = await provider.transcribe(wav)
                    stream = None
            result = {"type": "transcript", "turn_id": turn_id, "text": text}
        except (TranscriptionError, TimeoutError):
            result = {"type": "transcription_error", "turn_id": turn_id, "code": "transcription_failed"}
            logger.warning(
                "transcription_failed turn=%s provider=%s elapsed_ms=%.0f",
                turn_id, provider.name, (time.perf_counter() - started) * 1000,
            )
        if has_samples:
            result["transcription_request_ms"] = (time.perf_counter() - started) * 1000
            result["transcription_provider"] = provider.name + (" live" if stream else "")

        try:
            async with send_lock:
                if not await can_send():
                    return
                await websocket.send_json(result)
                if result["type"] == "transcription_error" and latest_turn_id == turn_id:
                    await send_booking_response({
                        "type": "booking_retry", "turn_id": turn_id, "draft_version": booking.draft.version,
                        "text": "I didn't catch that. Could you repeat what you just said?",
                    })
            if booking_extractor is not None:
                await send_booking_draft(booking_extractor, turn_id, text, previous_turn, turn_readback, turn_requested_field)
            if hands_free:
                async with send_lock:
                    if websocket.application_state == WebSocketState.CONNECTED and await can_send():
                        await websocket.send_json({"type": "turn_processed", "turn_id": turn_id})
        except WebSocketDisconnect:
            return

    try:
        if call_id is not None:
            await websocket.send_json({"type": "booking_session", "resumed": resumed, "demo_disconnect": demo_disconnect})
        if resumed:
            logger.info("booking_session_resumed generation=%s", generation)
            booking.record("reconnected")
            response = call.restore_response()
            await websocket.send_json({**booking.snapshot("resume"), "restored": True})
            if response is not None:
                latest_turn_id = response["turn_id"]
                if response.get("status") == "booked":
                    booking.record("outcome_recovered", reservation_id=response["reservation_id"])
                await send_booking_response({**response, "restored": True})
            await send_trace()
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

            chunk = message.get("bytes")
            if chunk is not None:
                response = session.receive_pcm(chunk)
                if response is None and chunk:
                    if live is None and isinstance(transcriber, DeepgramTranscriber) and session.sample_rate:
                        live = transcriber.start_stream(session.sample_rate)
                        streams.add(live.task)
                        live.task.add_done_callback(streams.discard)
                    if live:
                        live.feed(chunk)
            else:
                if not await can_send():
                    async with send_lock:
                        await websocket.close(code=1008)
                    return
                if demo_disconnect and is_demo_disconnect_command(message["text"]):
                    async with send_lock:
                        call.drop_next_booking = True
                        logger.info("booking_demo_armed generation=%s", generation)
                        await websocket.send_json({"type": "demo_disconnect_armed"})
                    continue
                response = session.receive_control(message["text"])
                if live and session.sample_rate is None and not isinstance(response, CompletedTurn):
                    live.task.cancel()
                    live = None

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
                            previous_draft_turn, readback_at_start, requested_field_at_start, response.hands_free, live,
                        )
                    )
                    live = None
                    if booking_extractor is not None:
                        previous_draft_turn = task
                    pending.add(task)
                    task.add_done_callback(pending.discard)
                elif response.hands_free:
                    async with send_lock:
                        await websocket.send_json({"type": "turn_processed", "turn_id": response.turn_id})
            elif response is not None:
                async with send_lock:
                    if response["type"] == "turn_started":
                        readback_at_start = booking.confirmation.pending
                        requested_field_at_start = booking.requested_field
                        latest_turn_id = response["turn_id"]
                        if speech_task is not None:
                            speech_task.cancel()
                    await websocket.send_json(response)
    except WebSocketDisconnect:
        return
    finally:
        calls.detach(call, generation)
        tasks = (*pending, *streams)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
