import asyncio
import base64
import json
import logging
import time
from contextlib import aclosing, asynccontextmanager
from uuid import UUID

from starlette.websockets import WebSocketState

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import httpx2

from accounts import (
    SESSION_COOKIE, configured_frontend_origin, current_account, origin_allowed, router as accounts_router, token_hash,
)
from audio_turn import AudioTurnSession, CompletedTurn
from booking_confirmation import BookingReadback, confirmation_decision
from booking_draft import (
    BookingExtractionError, BookingExtractor, RequestedFields, configured_booking_extractor,
    OpenAIBookingExtractor, OPENAI_MODELS, configured_openai_key,
)
from booking_sessions import BookingCalls, configured_demo_disconnect
from database import configured_sessions
from demo_inventory import router as inventory_router
from reservations import configured_reservation_service
from speech_synthesis import SpeechSynthesizer, SynthesisError, configured_synthesizer
from transcription import complete_answer, TRANSCRIPTION_TIMEOUT_SECONDS, DeepgramLiveTurn, Transcriber, TranscriptionError, configured_transcriber
from wav_encoder import encode_wav
from provisional import Provisional, party_correction
from deterministic_updates import deterministic_update
from speech_probe import SpeechProbe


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
async def audio_turn(websocket: WebSocket, call_id: UUID | None = None, model: str = "local") -> None:
    async def signed_in() -> bool:
        return await asyncio.to_thread(current_account, websocket) is not None

    if not origin_allowed(websocket) or not await signed_in():
        await websocket.close(code=1008)
        return
    await websocket.accept()
    if model != "local" and model not in OPENAI_MODELS:
        await websocket.send_json({"type": "model_error", "message": "Choose a supported booking model."})
        await websocket.close(code=1008)
        return
    api_key = configured_openai_key() if model != "local" else ""
    if model != "local" and not api_key:
        await websocket.send_json({"type": "model_error", "message": "This model is unavailable until OPENAI_API_KEY is set on the backend."})
        await websocket.close(code=1008)
        return
    session = AudioTurnSession()
    measure_latency = websocket.query_params.get("latency_timing") == "1"
    calls: BookingCalls = websocket.app.state.booking_calls
    call, resumed = calls.attach(token_hash(websocket.cookies[SESSION_COOKIE]), call_id, websocket.app.state.reservations)
    generation = call.generation
    booking = call.conversation
    demo_disconnect = websocket.app.state.demo_disconnect and call_id is not None
    transcriber: Transcriber | None = websocket.app.state.transcriber
    booking_extractor: BookingExtractor | None = websocket.app.state.booking_extractor
    openai_client = httpx2.AsyncClient(timeout=30.0) if model != "local" else None
    if openai_client is not None:
        booking_extractor = OpenAIBookingExtractor(openai_client, api_key, model)
    synthesizer: SpeechSynthesizer | None = getattr(websocket.app.state, "synthesizer", None)
    speech_session = synthesizer.call_session() if hasattr(synthesizer, "call_session") else None
    send_lock = asyncio.Lock()
    pending: set[asyncio.Task[None]] = set()
    previous_draft_turn: asyncio.Task[None] | None = None
    readback_at_start: BookingReadback | None = None
    requested_field_at_start: RequestedFields | None = None
    latest_turn_id: str | None = None
    speech_task: asyncio.Task[None] | None = None
    live_turn: DeepgramLiveTurn | None = None

    lead = None
    lead_used = False

    def observe_turn(live, turn_id):
        probe_enabled = websocket.query_params.get("speculation_probe") == "1"
        live.speech_probe = (
            SpeechProbe(booking, requested_field_at_start,
                        websocket.query_params.get("deterministic") == "1")
            if probe_enabled else None
        )
        if openai_client is not None and websocket.query_params.get("precompute") == "1":
            live.proposal = Provisional(booking_extractor, requested_field_at_start, live.timings)
            if live.speech_probe is not None:
                live.proposal.on_ready = live.speech_probe.offer

        async def revision(text):
            if live.speech_probe is not None:
                live.speech_probe.revise(text)
            if live.proposal:
                live.proposal.revise(text, complete_answer(text) and confirmation_decision(text) is None)
            async with send_lock:
                if live_turn is live:
                    await websocket.send_json({"type": "endpoint_hint", "turn_id": turn_id,
                                               "complete": complete_answer(text), "has_words": bool(text.strip())})
        live.on_revision = revision

    async def can_send() -> bool:
        return await signed_in() and call.generation == generation

    async def send_trace() -> None:
        if call_id is not None and booking.trace:
            await websocket.send_json({"type": "booking_trace", "events": list(booking.trace)})

    async def send_booking_audio(
        provider: SpeechSynthesizer, event_type: str, turn_id: str, version: int, text: str
    ) -> None:
        synthesis_started = time.perf_counter()
        streamed = False
        try:
            async with asyncio.timeout(10):
                if hasattr(provider, "stream_pcm"):
                    chunks = []
                    stream = speech_session or provider
                    async with aclosing(stream.stream_pcm(text)) as audio_stream:
                        async for chunk in audio_stream:
                            chunks.append(chunk)
                            async with send_lock:
                                if latest_turn_id != turn_id or not await can_send():
                                    return
                                await websocket.send_json({
                                    "type": f"{event_type}_audio_chunk", "turn_id": turn_id,
                                    "draft_version": version, "pcm_base64": base64.b64encode(chunk).decode("ascii"),
                                    "sample_rate": 24000,
                                    **({"speech_connection": speech_session.timings}
                                       if measure_latency and speech_session and not streamed else {}),
                                    **({"synthesis_first_chunk_ms": (time.perf_counter() - synthesis_started) * 1000}
                                       if not streamed and measure_latency else {}),
                                })
                            streamed = True
                    pcm = b"".join(chunks)
                    if not pcm:
                        raise SynthesisError("Deepgram returned empty audio")
                    result = {"type": f"{event_type}_audio", "wav_base64": base64.b64encode(
                        encode_wav(pcm, 24000)).decode("ascii"), "audio_format": "wav"}
                else:
                    audio = await provider.synthesize_mp3(text)
                    result = {"type": f"{event_type}_audio", "mp3_base64": base64.b64encode(audio).decode("ascii")}
        except (SynthesisError, TimeoutError):
            result = {"type": f"{event_type}_audio_error"}

        if measure_latency:
            result["synthesis_ms"] = (time.perf_counter() - synthesis_started) * 1000
        if streamed:
            result["streamed"] = True

        async with send_lock:
            if latest_turn_id == turn_id and await can_send():
                try:
                    await websocket.send_json({**result, "turn_id": turn_id, "draft_version": version})
                except WebSocketDisconnect:
                    return

    async def send_booking_response(event: dict, extraction_ms: float | None = None,
                                    reservation_write_ms: float | None = None) -> None:
        nonlocal speech_task
        audio_pending = synthesizer is not None and latest_turn_id == event["turn_id"]
        metrics = {}
        if measure_latency:
            if extraction_ms is not None:
                metrics["extraction_ms"] = extraction_ms
            if reservation_write_ms is not None:
                metrics["reservation_write_ms"] = reservation_write_ms
        await websocket.send_json({**event, "audio_pending": audio_pending, **metrics})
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
        live: DeepgramLiveTurn | None,
    ):
        nonlocal lead_used
        if not transcript.strip():
            if previous_turn is not None:
                await previous_turn
            return

        decision = confirmation_decision(transcript)
        update = None
        extraction_ms = None
        if decision is None:
            rules_enabled = websocket.query_params.get("deterministic") == "1"
            rule_hit = False
            if (lead and lead.done() and not lead.cancelled() and not lead_used
                    and live and complete_answer(transcript) and " under " in transcript.lower()
                    and lead.result()):
                async with send_lock:
                    if latest_turn_id == turn_id and await can_send():
                        lead_used = True
                        await websocket.send_json({"type": "booking_lead", "turn_id": turn_id,
                                                   "pcm_base64": base64.b64encode(lead.result()).decode("ascii")})
            extraction_started = time.perf_counter()
            try:
                async with asyncio.timeout(30):
                    if rules_enabled:
                        update = deterministic_update(transcript, turn_requested_field)
                        rule_hit = update is not None
                    if update is None and not rules_enabled and turn_readback is not None and live and live.proposal:
                        update = party_correction(transcript)
                    if update is None and live and live.proposal:
                        update = await live.proposal.resolve(transcript)
                    if update is None:
                        update = await extractor.extract(transcript, turn_requested_field)
                    if measure_latency and live and live.proposal:
                        await websocket.send_json({"type": "draft_timing", "turn_id": turn_id,
                                                   "hit": live.timings.get("hit", False),
                                                   "speculative_calls": live.timings.get("speculative_calls", 0)})
            except (BookingExtractionError, TimeoutError):
                pass
            extraction_ms = (time.perf_counter() - extraction_started) * 1000
            if measure_latency and rules_enabled:
                await websocket.send_json({"type": "extraction_timing", "turn_id": turn_id,
                    "method": "deterministic" if rule_hit else "fallback",
                    "extraction_ms": extraction_ms})

        # Provider requests can overlap. Draft changes follow the order of completed turns.
        if previous_turn is not None:
            await previous_turn

        async with send_lock:
            if not await can_send():
                return
            if booking.clear_if_reset() or (decision is None and update is None):
                call.last_response = None
                booking.requested_field = None
            previous_version = booking.draft.version
            events = booking.respond(turn_id, transcript, decision, update, turn_readback)
            reservation_write_ms = booking.last_booking_write_ms
            response = next((event for event in events if "text" in event), None)
            probe = getattr(live, "speech_probe", None)
            if probe is not None and decision is None:
                await websocket.send_json({"type": "speech_probe", "turn_id": turn_id,
                    **probe.validate(transcript, response, previous_version, booking.draft.draft.model_dump())})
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
                await send_booking_response(response, extraction_ms, reservation_write_ms)
            await send_trace()

    async def send_transcript(
        provider: Transcriber,
        turn_id: str,
        wav: bytes,
        has_samples: bool,
        live: DeepgramLiveTurn | None,
        previous_turn: asyncio.Task[None] | None,
        turn_readback: BookingReadback | None,
        turn_requested_field: RequestedFields | None,
        hands_free: bool,
    ):
        started = time.perf_counter()
        text = ""
        result: dict[str, str | float]
        try:
            async with asyncio.timeout(TRANSCRIPTION_TIMEOUT_SECONDS):
                if has_samples:
                    if live is not None:
                        try:
                            text = await live.finish()
                        except TranscriptionError:
                            live.mark("live_error")
                    if not text:
                        if live is not None:
                            live.mark("fallback_start")
                        try:
                            text = await provider.transcribe(wav)
                        finally:
                            if live is not None:
                                live.mark("fallback_end")
                else:
                    if live is not None:
                        live.cancel()
            result = {"type": "transcript", "turn_id": turn_id, "text": text}
        except (TranscriptionError, TimeoutError):
            result = {"type": "transcription_error", "turn_id": turn_id, "code": "transcription_failed"}
            logger.warning(
                "transcription_failed turn=%s provider=%s elapsed_ms=%.0f",
                turn_id, provider.name, (time.perf_counter() - started) * 1000,
            )
        if has_samples:
            result["transcription_request_ms"] = (time.perf_counter() - started) * 1000
            result["transcription_provider"] = provider.name
            if measure_latency and live is not None:
                result["live_timing_ms"] = live.timings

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
                await send_booking_draft(booking_extractor, turn_id, text, previous_turn, turn_readback, turn_requested_field, live)
            if hands_free:
                async with send_lock:
                    if websocket.application_state == WebSocketState.CONNECTED and await can_send():
                        await websocket.send_json({"type": "turn_processed", "turn_id": turn_id})
        except WebSocketDisconnect:
            return
        finally:
            probe = getattr(live, "speech_probe", None)
            if probe is not None:
                probe.close()
            if live and live.proposal:
                live.proposal.cancel()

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
                if response is None and live_turn is not None:
                    live_turn.feed(chunk)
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

            if isinstance(response, CompletedTurn):
                completed_live, live_turn = live_turn, None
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
                            completed_live,
                            previous_draft_turn, readback_at_start, requested_field_at_start, response.hands_free,
                        )
                    )
                    if booking_extractor is not None:
                        previous_draft_turn = task
                    pending.add(task)
                    task.add_done_callback(pending.discard)
                elif response.hands_free:
                    if completed_live is not None:
                        completed_live.cancel()
                    async with send_lock:
                        await websocket.send_json({"type": "turn_processed", "turn_id": response.turn_id})
            elif response is not None:
                async with send_lock:
                    if response["type"] == "turn_started":
                        if transcriber is not None and hasattr(transcriber, "start_stream"):
                            live_turn = transcriber.start_stream(json.loads(message["text"])["sample_rate"])
                        readback_at_start = booking.confirmation.pending
                        if (response.get("interrupted_readback") and readback_at_start is not None
                                and call.last_response is not None
                                and call.last_response.get("type") == "booking_readback"):
                            booking.confirmation.pending = None
                        requested_field_at_start = booking.requested_field
                        latest_turn_id = response["turn_id"]
                        if live_turn is not None and json.loads(message["text"]).get("hands_free"):
                            observe_turn(live_turn, latest_turn_id)
                        if speech_task is not None:
                            speech_task.cancel()
                        if speech_session is not None:
                            speech_session.preconnect()
                            if (not lead_used and websocket.query_params.get("lead") == "1"
                                    and json.loads(message["text"]).get("hands_free")
                                    and hasattr(synthesizer, "prepare_lead")):
                                lead = synthesizer.prepare_lead()
                    elif response["type"] == "turn_cancelled" and live_turn is not None:
                        live_turn.cancel()
                        live_turn = None
                    await websocket.send_json(response)
    except WebSocketDisconnect:
        return
    finally:
        if live_turn is not None:
            live_turn.cancel()
        calls.detach(call, generation)
        tasks = tuple(pending)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if speech_session is not None:
            await speech_session.close()
        if openai_client is not None:
            await openai_client.aclose()
