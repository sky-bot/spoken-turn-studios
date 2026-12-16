import asyncio
import json
import struct
import wave
from datetime import date
from io import BytesIO
from pathlib import Path
from time import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from accounts import SESSION_COOKIE, token_hash
from booking_draft import BookingExtractionError, BookingUpdate
from database import Account, AccountSession
from main import app
from reservations import MockReservationService, ReservationRequest
from speech_synthesis import SynthesisError
from transcription import TranscriptionError


@pytest.fixture
def client(account_database):
    with TestClient(app) as client:
        app.state.booking_extractor = None
        app.state.reservations = MockReservationService(lambda: date(2026, 12, 7))
        account_id = uuid4()
        token = str(uuid4())
        with app.state.account_sessions() as session:
            session.add(Account(
                id=account_id, username="Tester", username_key="tester", email="guest@example.com",
                password_hash="unused",
            ))
            session.flush()
            session.add(AccountSession(token_hash=token_hash(token), account_id=account_id, expires_at=int(time()) + 3600))
            session.commit()
        client.cookies.set(SESSION_COOKIE, token)
        yield client


@pytest.fixture
def turn_start():
    return {
        "type": "turn_start",
        "turn_id": "turn-001",
        "sample_rate": 48000,
        "channels": 1,
        "format": "pcm_s16le",
    }


def test_accepts_valid_turn(client, turn_start):
    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-001"}


def test_signout_suppresses_inflight_booking_question_audio(client, turn_start):
    class FakeTranscriber:
        name = "Test recognizer"

        async def transcribe(self, wav):
            return "Friday for four under Priya."

    class FakeExtractor:
        async def extract(self, transcript, requested_field=None):
            return BookingUpdate(date="Friday", time=None, party_size=4, guest_name="Priya", unclear_fields=[])

    class PausedSynthesizer:
        started = asyncio.Event()
        release = asyncio.Event()
        task = None

        async def synthesize_mp3(self, text):
            self.task = asyncio.current_task()
            self.started.set()
            await self.release.wait()
            return b"ID3"

        async def finish(self):
            self.release.set()
            assert self.task is not None
            await asyncio.wait_for(self.task, timeout=5)

    synthesizer = PausedSynthesizer()
    app.state.transcriber = FakeTranscriber()
    app.state.booking_extractor = FakeExtractor()
    app.state.synthesizer = synthesizer

    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_start["turn_id"], "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        ws.receive_bytes()
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json()["type"] == "booking_question"
        client.portal.call(asyncio.wait_for, synthesizer.started.wait(), 5)

        assert client.post("/auth/logout").status_code == 204
        client.portal.call(synthesizer.finish)
        ws.send_json({**turn_start, "turn_id": "next"})
        with pytest.raises(WebSocketDisconnect) as disconnected:
            ws.receive_json()
        assert disconnected.value.code == 1008


@pytest.mark.parametrize(
    "invalid_fields",
    [
        {"format": "mp3"},
        {"channels": 2},
        {"channels": True},
        {"sample_rate": 0},
        {"sample_rate": 0x80000000},
        {"sample_rate": "48000"},
        {"turn_id": " "},
        {"type": "unknown"},
    ],
)
def test_rejects_invalid_start_and_allows_retry(client, turn_start, invalid_fields):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({**turn_start, **invalid_fields})
        assert ws.receive_json() == {"type": "error", "code": "invalid_turn_start"}

        ws.send_json(turn_start)
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-001"}


def test_duplicate_start_preserves_existing_turn(client, turn_start):
    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-001"}

        ws.send_json({**turn_start, "turn_id": "turn-002"})
        assert ws.receive_json() == {
            "type": "error",
            "code": "turn_already_active",
            "turn_id": "turn-001",
        }


def test_each_connection_can_open_its_own_turn(client, turn_start):
    with client.websocket_connect("/ws") as first, client.websocket_connect("/ws") as second:
        first.send_json(turn_start)
        assert first.receive_json() == {"type": "turn_started", "turn_id": "turn-001"}

        second.send_json({**turn_start, "turn_id": "turn-002"})
        assert second.receive_json() == {"type": "turn_started", "turn_id": "turn-002"}


def test_handles_malformed_json_and_binary_messages(client, turn_start):
    with client.websocket_connect("/ws") as ws:
        ws.send_text("{")
        assert ws.receive_json() == {"type": "error", "code": "invalid_turn_start"}

        ws.send_bytes(b"\x00\x00")
        assert ws.receive_json() == {"type": "error", "code": "no_active_turn"}

        ws.send_json(turn_start)
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-001"}


def test_returns_wav_with_partial_tail_and_accepts_another_turn(client, turn_start):
    sample_rate = 44100
    full_chunk = struct.pack("<hhhh", -32768, 0, 32767, -1) * 220 + b"\x00\x01\x02\x03"
    tail = struct.pack("<hhh", 0, 258, -258)
    pcm = full_chunk + tail
    with client.websocket_connect("/ws") as ws:
        ws.send_json({**turn_start, "sample_rate": sample_rate})
        assert ws.receive_json()["type"] == "turn_started"

        ws.send_bytes(full_chunk)
        ws.send_bytes(tail)
        ws.send_json({"type": "turn_end", "turn_id": "turn-001", "pcm_bytes": len(pcm)})
        ended = ws.receive_json()
        assert ended.pop("wav_encode_ms") >= 0
        assert ended == {
            "type": "turn_ended",
            "turn_id": "turn-001",
            "received_bytes": len(pcm),
        }
        with wave.open(BytesIO(ws.receive_bytes()), "rb") as recording:
            assert recording.getnchannels() == 1
            assert recording.getsampwidth() == 2
            assert recording.getframerate() == sample_rate
            assert recording.getnframes() == len(pcm) // 2
            assert recording.readframes(recording.getnframes()) == pcm

        ws.send_json({**turn_start, "turn_id": "turn-002"})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-002"}
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": "turn-002", "pcm_bytes": 2})
        assert ws.receive_json()["received_bytes"] == 2
        with wave.open(BytesIO(ws.receive_bytes()), "rb") as recording:
            assert recording.getframerate() == turn_start["sample_rate"]
            assert recording.readframes(recording.getnframes()) == bytes(2)


def test_count_mismatch_rejects_turn_and_allows_restart(client, turn_start):
    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(1920))
        ws.send_json({"type": "turn_end", "turn_id": "turn-001", "pcm_bytes": 2048})
        assert ws.receive_json() == {
            "type": "error",
            "code": "pcm_byte_count_mismatch",
            "turn_id": "turn-001",
            "received_bytes": 1920,
        }

        ws.send_json({**turn_start, "turn_id": "turn-002"})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-002"}


def test_transcription_does_not_block_the_next_turn(client, turn_start):
    class FakeTranscriber:
        name = "Test recognizer"
        calls = []
        second_turn = asyncio.Event()

        async def transcribe(self, wav):
            self.calls.append(wav)
            if len(self.calls) == 1:
                await self.second_turn.wait()
                return "Friday at seven."
            self.second_turn.set()
            return "For four, under Priya."

    provider = FakeTranscriber()
    app.state.transcriber = provider

    with client.websocket_connect("/ws") as ws:
        wavs = []
        for turn_id, pcm in (("turn-001", b"\x01\x00"), ("turn-002", b"\x02\x00")):
            ws.send_json({**turn_start, "turn_id": turn_id})
            assert ws.receive_json() == {"type": "turn_started", "turn_id": turn_id}
            ws.send_bytes(pcm)
            ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": len(pcm)})
            ended = ws.receive_json()
            assert ended.pop("wav_encode_ms") >= 0
            assert ended == {"type": "turn_ended", "turn_id": turn_id, "received_bytes": 2}
            wavs.append(ws.receive_bytes())
        replies = [ws.receive_json(), ws.receive_json()]

    assert provider.calls == wavs
    assert all(reply["transcription_request_ms"] >= 0 for reply in replies)
    assert all(reply["transcription_provider"] == "Test recognizer" for reply in replies)
    assert {reply["turn_id"]: reply["text"] for reply in replies if reply["type"] == "transcript"} == {
        "turn-001": "Friday at seven.",
        "turn-002": "For four, under Priya.",
    }


@pytest.mark.parametrize("extraction_fails", [False, True])
def test_reservation_draft_follows_the_transcript(client, turn_start, extraction_fails):
    class FakeTranscriber:
        name = "Test recognizer"
        texts = iter(("Friday at seven, for four, under Priya.", "Seven P.M."))

        async def transcribe(self, wav):
            return next(self.texts)

    class FakeExtractor:
        async def extract(self, transcript, requested_field=None):
            if transcript == "Seven P.M.":
                assert requested_field == "time"
                return BookingUpdate(date=None, time="Seven P.M.", party_size=None, guest_name=None, unclear_fields=[])
            assert transcript == "Friday at seven, for four, under Priya."
            assert requested_field is None
            if extraction_fails:
                raise BookingExtractionError("provider failure")
            return BookingUpdate(date="Friday", time="seven", party_size=4, guest_name="Priya", unclear_fields=["time"])

    app.state.transcriber = FakeTranscriber()
    app.state.booking_extractor = FakeExtractor()

    class FakeSynthesizer:
        async def synthesize_mp3(self, text):
            return b"ID3"

    app.state.synthesizer = FakeSynthesizer()

    def complete_turn(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["type"] == "transcript"

    with client.websocket_connect("/ws") as ws:
        complete_turn(ws, "turn-001")
        message = ws.receive_json()
        if extraction_fails:
            assert message == {
                "type": "booking_draft_error", "turn_id": "turn-001", "code": "booking_extraction_failed",
            }
        else:
            assert message == {
                "type": "booking_draft",
                "turn_id": "turn-001",
                "draft": {"date": "Friday", "time": None, "party_size": 4, "guest_name": "Priya"},
                "missing_fields": ["time"],
                "draft_version": 1,
            }
            assert ws.receive_json() == {
                "type": "booking_question", "turn_id": "turn-001", "draft_version": 1,
                "field": "time", "text": "What time would you like? Please include A.M. or P.M.",
                "audio_pending": True,
            }
            assert ws.receive_json() == {
                "type": "booking_question_audio", "turn_id": "turn-001", "draft_version": 1,
                "mp3_base64": "SUQz",
            }
            complete_turn(ws, "time-reply")
            completed = ws.receive_json()
            assert completed["draft_version"] == 2
            assert completed["draft"] == {"date": "Friday", "time": "Seven P.M.", "party_size": 4, "guest_name": "Priya"}
            assert ws.receive_json()["type"] == "booking_readback"
            assert ws.receive_json()["type"] == "booking_readback_audio"


def test_booking_draft_applies_turns_in_order_and_preserves_fields_on_failure(client, turn_start):
    class FakeTranscriber:
        name = "Test recognizer"
        texts = iter((
            "Friday at 7 PM for six.",
            "Actually, make that four under Akash.",
            "Try a different date.",
            "",
            "Actually, change the time to eight.",
            "For two.",
        ))

        async def transcribe(self, wav):
            return next(self.texts)

    class FakeExtractor:
        later_turn_ready = asyncio.Event()

        async def extract(self, transcript, requested_field=None):
            fields = dict(date=None, time=None, party_size=None, guest_name=None, unclear_fields=[])
            if transcript.startswith("Friday"):
                await self.later_turn_ready.wait()
                fields.update(date="Friday", time="7 PM", party_size=6)
            elif transcript.startswith("Actually, make"):
                self.later_turn_ready.set()
                fields.update(party_size=4, guest_name="Akash")
            elif transcript.startswith("Try"):
                raise BookingExtractionError("provider failure")
            elif transcript.startswith("Actually, change"):
                fields.update(unclear_fields=["time"])
            else:
                assert transcript == "For two."
                fields.update(party_size=2)
            return BookingUpdate(**fields)

    app.state.transcriber = FakeTranscriber()
    app.state.booking_extractor = FakeExtractor()

    def complete_turn(ws, number):
        turn_id = f"turn-{number}"
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": turn_id}
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        transcript = ws.receive_json()
        assert (transcript["type"], transcript["turn_id"]) == ("transcript", turn_id)

    with client.websocket_connect("/ws") as ws:
        complete_turn(ws, 1)
        complete_turn(ws, 2)
        first, second = ws.receive_json(), ws.receive_json()
        assert (first["turn_id"], first["draft_version"]) == ("turn-1", 1)
        assert (second["turn_id"], second["draft_version"]) == ("turn-2", 2)
        assert second["draft"] == {"date": "Friday", "time": "7 PM", "party_size": 4, "guest_name": "Akash"}
        assert ws.receive_json()["type"] == "booking_readback"

        complete_turn(ws, 3)
        assert ws.receive_json()["type"] == "booking_draft_error"
        assert ws.receive_json()["type"] == "booking_response"
        complete_turn(ws, 4)
        complete_turn(ws, 5)
        correction = ws.receive_json()
        assert correction["turn_id"] == "turn-5"
        assert correction["draft_version"] == 3
        assert correction["draft"] == {"date": "Friday", "time": None, "party_size": 4, "guest_name": "Akash"}
        assert correction["missing_fields"] == ["time"]
        assert ws.receive_json()["field"] == "time"

    with client.websocket_connect("/ws") as ws:
        complete_turn(ws, 6)
        fresh = ws.receive_json()
        assert fresh["draft_version"] == 1
        assert fresh["draft"] == {"date": None, "time": None, "party_size": 2, "guest_name": None}
        assert ws.receive_json()["fields"] == ["date", "time", "guest_name"]


@pytest.mark.parametrize("synthesis_fails", [False, True])
def test_confirmation_is_tied_to_the_readback_at_turn_start(client, turn_start, synthesis_fails):
    class FakeTranscriber:
        name = "Test recognizer"
        texts = iter((
            "Friday at 7 PM for six under Akash.",
            "Yes, but make it four.",
            "Yes.",
            "Yes, that's correct.",
            "Yes.",
        ))
        third_turn_transcribing = asyncio.Event()
        calls = 0

        async def transcribe(self, wav):
            self.calls += 1
            if self.calls == 3:
                self.third_turn_transcribing.set()
            return next(self.texts)

    recognizer = FakeTranscriber()

    class FakeExtractor:
        async def extract(self, transcript, requested_field=None):
            if transcript == "Friday at 7 PM for six under Akash.":
                return BookingUpdate(date="Friday", time="7 PM", party_size=6, guest_name="Akash", unclear_fields=[])
            assert transcript == "Yes, but make it four."
            await recognizer.third_turn_transcribing.wait()
            return BookingUpdate(date=None, time=None, party_size=4, guest_name=None, unclear_fields=[])

    app.state.transcriber = recognizer
    app.state.booking_extractor = FakeExtractor()

    class FakeSynthesizer:
        async def synthesize_mp3(self, text):
            assert text in (
                "Friday, December 11, 2026 at 7 PM for 6 guests, under Akash. Is that correct? Please say yes or no.",
                "You're booked for Friday, December 11, 2026 at 7 PM for 4 guests, under Akash. Thank you for booking with us.",
            )
            if synthesis_fails:
                raise SynthesisError("test failure")
            return b"ID3"

    app.state.synthesizer = FakeSynthesizer()

    def complete_turn(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": turn_id}
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        transcript = ws.receive_json()
        assert (transcript["type"], transcript["turn_id"]) == ("transcript", turn_id)

    with client.websocket_connect("/ws") as ws:
        complete_turn(ws, "first")
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json() == {
            "type": "booking_readback", "turn_id": "first", "draft_version": 1, "audio_pending": True,
            "text": "Friday, December 11, 2026 at 7 PM for 6 guests, under Akash. Is that correct? Please say yes or no.",
        }
        audio = ws.receive_json()
        assert audio["draft_version"] == 1
        assert audio["turn_id"] == "first"
        if synthesis_fails:
            assert audio["type"] == "booking_readback_audio_error"
        else:
            assert audio["type"] == "booking_readback_audio"
            assert audio["mp3_base64"] == "SUQz"
        complete_turn(ws, "correction")
        complete_turn(ws, "early-yes")
        assert ws.receive_json()["draft"]["party_size"] == 4
        assert ws.receive_json() == {
            "type": "booking_readback", "turn_id": "correction", "draft_version": 2, "audio_pending": False,
            "text": "Friday, December 11, 2026 at 7 PM for 4 guests, under Akash. Is that correct? Please say yes or no.",
        }
        early = ws.receive_json()
        assert (early["type"], early["turn_id"]) == ("booking_draft", "early-yes")

        complete_turn(ws, "current-yes")
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json() == {
            "type": "booking_confirmation", "turn_id": "current-yes", "draft_version": 2, "status": "confirmed",
        }
        result = ws.receive_json()
        assert result["status"] == "booked"
        assert result["reservation_id"]
        audio = ws.receive_json()
        assert (audio["turn_id"], audio["draft_version"]) == ("current-yes", 2)
        assert audio["type"] == ("booking_response_audio_error" if synthesis_fails else "booking_response_audio")

        complete_turn(ws, "duplicate-yes")
        assert ws.receive_json()["type"] == "booking_draft"
        # The next acknowledgement would instead be a duplicate confirmation if one was emitted.
        ws.send_json({**turn_start, "turn_id": "next"})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "next"}


@pytest.fixture
def scripted_booking(client, turn_start):
    class Transcriber:
        name = "Test recognizer"
        texts = iter(["Today at 7 PM for six under Priya.", "Actually four.", "Yeah, that is right. Thanks!", "Yes."])

        async def transcribe(self, wav):
            return next(self.texts)

    class Extractor:
        async def extract(self, transcript, requested_field=None):
            if transcript == "Actually four.":
                return BookingUpdate(date=None, time=None, party_size=4, guest_name=None, unclear_fields=[])
            return BookingUpdate(date="Today", time="7 PM", party_size=6, guest_name="Priya", unclear_fields=[])

    class Synthesizer:
        async def synthesize_mp3(self, text):
            return b"ID3"

    app.state.transcriber = Transcriber()
    app.state.booking_extractor = Extractor()
    app.state.synthesizer = Synthesizer()
    app.state.demo_disconnect = True
    path = f"/ws?call_id={uuid4()}"

    def turn(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["type"] == "transcript"

    return path, turn


def test_replay_dropped_booking(client, scripted_booking):
    path, turn = scripted_booking
    with client.websocket_connect(path) as ws:
        assert ws.receive_json() == {"type": "booking_session", "resumed": False, "demo_disconnect": True}
        for turn_id, size in (("details", 6), ("correction", 4)):
            turn(ws, turn_id)
            assert ws.receive_json()["draft"]["party_size"] == size
            assert ws.receive_json()["type"] == "booking_readback"
            assert ws.receive_json()["type"] == "booking_readback_audio"
        ws.send_json({"type": "demo_disconnect_after_booking"})
        assert ws.receive_json()["type"] == "demo_disconnect_armed"
        turn(ws, "confirm")
        with pytest.raises(WebSocketDisconnect) as disconnected:
            ws.receive_json()
        assert disconnected.value.code == 1012

    capacity = client.get("/auth/demo-reservations").json()[0]
    assert (capacity["reservations"], capacity["guests"]) == (4, 16)
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["resumed"]
        assert ws.receive_json()["draft"]["party_size"] == 4
        outcome = ws.receive_json()
        trace = ws.receive_json()["events"]
        assert ws.receive_json()["type"] == "booking_response_audio"
        assert outcome["restored"] and outcome["status"] == "booked"
        assert "for 4 guests" in outcome["text"]
        assert outcome["text"].endswith("Thank you for booking with us.")
        assert [item["event"] for item in trace] == [
            "draft_confirmed", "booking_attempt", "reservation_committed", "disconnected", "reconnected", "outcome_recovered",
        ]
        assert {item["attempt_id"] for item in trace} == {outcome["attempt_id"]}
        assert trace[2]["reservation_id"] == trace[-1]["reservation_id"] == outcome["reservation_id"]
        turn(ws, "repeated-confirm")
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json()["type"] == "booking_trace"
    assert client.get("/auth/demo-reservations").json()[0] == capacity
    print(json.dumps(trace, indent=2))


def test_reconnect_discards_partial_audio_and_retains_draft(client, scripted_booking, turn_start):
    path, turn = scripted_booking
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["type"] == "booking_session"
        turn(ws, "details")
        assert ws.receive_json()["draft"]["party_size"] == 6
        assert ws.receive_json()["type"] == "booking_readback"
        assert ws.receive_json()["type"] == "booking_readback_audio"
        ws.send_json({**turn_start, "turn_id": "interrupted"})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["resumed"]
        assert ws.receive_json()["draft"]["party_size"] == 6
        assert ws.receive_json()["restored"]
        assert ws.receive_json()["type"] == "booking_readback_audio"
        turn(ws, "repeated-turn")
        assert ws.receive_json()["draft"]["party_size"] == 4
        assert "for 4 guests" in ws.receive_json()["text"]


def test_interrupted_readback_requires_new_confirmation(client, turn_start):
    class Transcriber:
        name = "Test recognizer"
        texts = iter(("Today at 7 PM for six under Priya.", "Yes.", "Actually four.", "Yes."))

        async def transcribe(self, wav):
            return next(self.texts)

    class Extractor:
        async def extract(self, transcript, requested_field=None):
            if transcript.startswith("Today"):
                return BookingUpdate(date="Today", time="7 PM", party_size=6, guest_name="Priya", unclear_fields=[])
            assert transcript == "Actually four."
            return BookingUpdate(date=None, time=None, party_size=4, guest_name=None, unclear_fields=[])

    app.state.transcriber = Transcriber()
    app.state.booking_extractor = Extractor()
    app.state.synthesizer = None

    def complete(ws, turn_id, interrupted=False):
        ws.send_json({**turn_start, "turn_id": turn_id, **({"interrupted_readback": True} if interrupted else {})})
        started = ws.receive_json()
        assert started["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["type"] == "transcript"

    with client.websocket_connect("/ws") as ws:
        complete(ws, "details")
        assert ws.receive_json()["draft"]["party_size"] == 6
        assert ws.receive_json()["type"] == "booking_readback"

        complete(ws, "interrupted-yes", interrupted=True)
        assert ws.receive_json()["type"] == "booking_draft"
        assert all(day["reservations"] == 5 for day in client.get("/auth/demo-reservations").json())

        complete(ws, "correction")
        corrected = ws.receive_json()
        assert corrected["draft"]["party_size"] == 4
        assert corrected["draft"]["guest_name"] == "Priya"
        readback = ws.receive_json()
        assert readback["type"] == "booking_readback"
        assert "for 4 guests" in readback["text"]

        complete(ws, "current-yes")
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json()["status"] == "confirmed"
        assert ws.receive_json()["status"] == "booked"


def test_reset_recovers_original_day_after_alternative(client, scripted_booking):
    path, turn = scripted_booking
    today = app.state.reservations.today()
    app.state.reservations.book("seed-full", ReservationRequest(today, "noon", 20, "Demo"))
    with client.websocket_connect(path) as ws:
        assert ws.receive_json()["type"] == "booking_session"
        turn(ws, "details")
        draft = ws.receive_json()
        assert draft["draft"]["date"] == "2026-12-08"
        assert "I can offer Tuesday" in ws.receive_json()["text"]
        assert ws.receive_json()["type"] == "booking_readback_audio"
    assert client.post("/auth/demo-reservations/reset", headers={"Origin": "https://unrelated.example"}).status_code == 403
    result = client.post("/auth/demo-reservations/reset")
    assert result.status_code == 200
    assert len(result.json()) == 15
    assert {(day["reservations"], day["guests"]) for day in result.json()} == {(5, 20)}
    assert client.get("/auth/demo-reservations").json() == result.json()
    assert app.state.reservations.check(today, 20).status == "available"


@pytest.mark.parametrize("error", [TranscriptionError, TimeoutError])
def test_transcription_failure_prompts_for_repetition_and_preserves_playback(client, turn_start, error):
    class FailingTranscriber:
        name = "Failing recognizer"

        async def transcribe(self, wav):
            raise error("provider details stay on the server")

    class FakeSynthesizer:
        async def synthesize_mp3(self, text):
            assert text == "I didn't catch that. Could you repeat what you just said?"
            return b"ID3"

    app.state.transcriber = FailingTranscriber()
    app.state.synthesizer = FakeSynthesizer()

    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": "turn-001", "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        failure = ws.receive_json()
        assert failure.pop("transcription_request_ms") >= 0
        assert failure == {
            "type": "transcription_error", "turn_id": "turn-001", "code": "transcription_failed",
            "transcription_provider": "Failing recognizer",
        }
        assert ws.receive_json() == {
            "type": "booking_retry", "turn_id": "turn-001", "draft_version": 0, "audio_pending": True,
            "text": "I didn't catch that. Could you repeat what you just said?",
        }
        assert ws.receive_json() == {
            "type": "booking_retry_audio", "turn_id": "turn-001", "draft_version": 0,
            "mp3_base64": "SUQz",
        }
        ws.send_json({**turn_start, "turn_id": "turn-002"})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-002"}


def test_transcription_retry_keeps_the_pending_readback(client, turn_start):
    class Transcriber:
        name = "Test recognizer"
        answers = iter(("Tomorrow at 7 PM for four under Priya.", None, "Maybe.", "Yes."))

        async def transcribe(self, wav):
            answer = next(self.answers)
            if answer is None:
                raise TimeoutError
            return answer

    class Extractor:
        async def extract(self, transcript, requested_field=None):
            if transcript == "Maybe.":
                return BookingUpdate(date=None, time=None, party_size=None, guest_name=None, unclear_fields=[])
            assert transcript == "Tomorrow at 7 PM for four under Priya."
            return BookingUpdate(date="Tomorrow", time="7 PM", party_size=4, guest_name="Priya", unclear_fields=[])

    app.state.transcriber = Transcriber()
    app.state.booking_extractor = Extractor()
    app.state.synthesizer = None

    def turn(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        return ws.receive_json()

    with client.websocket_connect("/ws") as ws:
        assert turn(ws, "details")["type"] == "transcript"
        draft = ws.receive_json()
        assert ws.receive_json()["type"] == "booking_readback"

        assert turn(ws, "failed-answer")["type"] == "transcription_error"
        retry = ws.receive_json()
        assert retry["type"] == "booking_retry"
        assert retry["draft_version"] == draft["draft_version"]

        assert turn(ws, "ambiguous-answer")["type"] == "transcript"
        assert ws.receive_json()["draft"] == draft["draft"]
        retry = ws.receive_json()
        assert retry["type"] == "booking_retry"
        assert retry["text"] == "Please say yes to book, or no to change the details."

        assert turn(ws, "repeated-answer")["type"] == "transcript"
        assert ws.receive_json()["draft"] == draft["draft"]
        assert ws.receive_json()["status"] == "confirmed"
        assert ws.receive_json()["status"] == "booked"


def test_booking_asks_all_missing_details_and_accepts_them_together(client, turn_start):
    class Transcriber:
        name = "Test recognizer"
        answers = iter(("Tomorrow.", "7 PM, four, Priya.", "Yes."))

        async def transcribe(self, wav):
            return next(self.answers)

    class Extractor:
        async def extract(self, transcript, requested_field=None):
            if transcript == "Tomorrow.":
                assert requested_field is None
                return BookingUpdate(date="Tomorrow", time=None, party_size=None, guest_name=None, unclear_fields=[])
            assert requested_field == ("time", "party_size", "guest_name")
            return BookingUpdate(date=None, time="7 PM", party_size=4, guest_name="Priya", unclear_fields=[])

    class Synthesizer:
        async def synthesize_mp3(self, text):
            return b"ID3"

    app.state.transcriber = Transcriber()
    app.state.booking_extractor = Extractor()
    app.state.synthesizer = Synthesizer()

    def turn(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        ws.receive_bytes()
        assert ws.receive_json()["type"] == "transcript"
        return ws.receive_json()

    with client.websocket_connect("/ws") as ws:
        assert turn(ws, "date-only")["missing_fields"] == ["time", "party_size", "guest_name"]
        question = ws.receive_json()
        assert question["type"] == "booking_question"
        assert question["text"] == "Could you tell me the time including A.M. or P.M., the number of guests, and the name for the booking?"
        assert ws.receive_json()["type"] == "booking_question_audio"

        assert turn(ws, "remaining-details")["missing_fields"] == []
        assert ws.receive_json()["type"] == "booking_readback"
        assert ws.receive_json()["type"] == "booking_readback_audio"
        assert turn(ws, "confirmation")["type"] == "booking_draft"
        assert ws.receive_json()["status"] == "confirmed"
        outcome = ws.receive_json()
        assert outcome["reservation_id"]
        assert ws.receive_json()["type"] == "booking_response_audio"


def test_rejects_invalid_end_and_incomplete_samples(client, turn_start):
    with client.websocket_connect("/ws") as ws:
        end = {"type": "turn_end", "turn_id": "turn-001", "pcm_bytes": 2}
        ws.send_json(end)
        assert ws.receive_json() == {"type": "error", "code": "no_active_turn"}

        ws.send_json(turn_start)
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(1))
        assert ws.receive_json() == {"type": "error", "code": "invalid_pcm_chunk"}
        ws.send_json({**end, "pcm_bytes": "2"})
        assert ws.receive_json() == {"type": "error", "code": "invalid_turn_end"}
        ws.send_json({**end, "turn_id": "turn-002"})
        assert ws.receive_json() == {"type": "error", "code": "turn_id_mismatch"}
        ws.send_bytes(bytes(2))
        ws.send_json(end)
        assert ws.receive_json()["type"] == "turn_ended"


def test_hands_free_discards_cancelled_audio_and_completes_text_only_booking(client, scripted_booking, turn_start):
    app.state.synthesizer = None

    def complete(ws, turn_id):
        ws.send_json({**turn_start, "turn_id": turn_id, "hands_free": True})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": turn_id}
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["type"] == "transcript"
        events = []
        while (event := ws.receive_json())["type"] != "turn_processed":
            events.append(event)
        assert event["turn_id"] == turn_id
        return events

    with client.websocket_connect("/ws") as ws:
        ws.send_json({**turn_start, "turn_id": "discard", "hands_free": True})
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(4))
        ws.send_json({"type": "turn_cancel", "turn_id": "discard"})
        assert ws.receive_json() == {"type": "turn_cancelled", "turn_id": "discard"}
        readback = next(event for event in complete(ws, "request") if event["type"] == "booking_readback")
        assert readback["audio_pending"] is False
        complete(ws, "correction")
        result = next(event for event in complete(ws, "confirm") if event["type"] == "booking_response")
        assert result["status"] == "booked"
        assert result["reservation_id"]
        assert result["audio_pending"] is False

        complete(ws, "repeated-confirm")
    capacity = client.get("/auth/demo-reservations").json()[0]
    assert (capacity["reservations"], capacity["guests"]) == (4, 16)


HANDS_FREE_FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "hands-free"
HANDS_FREE_SPEECH_CASES = [
    case for case in json.loads((HANDS_FREE_FIXTURES / "cases.json").read_text(encoding="utf-8"))
    if case["turns"]
]


@pytest.mark.parametrize("case", HANDS_FREE_SPEECH_CASES, ids=lambda case: case["file"])
def test_hands_free_fixture_updates_draft_once(client, turn_start, case):
    path = HANDS_FREE_FIXTURES / case["file"]
    with wave.open(str(path), "rb") as recording:
        sample_rate = recording.getframerate()
        pcm = recording.readframes(recording.getnframes())

    class FixtureTranscriber:
        name = "Fixture recognizer"
        calls = 0

        async def transcribe(self, wav):
            self.calls += 1
            with wave.open(BytesIO(wav), "rb") as recorded:
                assert recorded.getframerate() == sample_rate
                assert recorded.readframes(recorded.getnframes()) == pcm
            return case["transcript"]

    class FixtureExtractor:
        calls = []

        async def extract(self, transcript, requested_field=None):
            self.calls.append(transcript)
            assert requested_field is None
            return BookingUpdate(**case["draft"], unclear_fields=[])

    transcriber = FixtureTranscriber()
    extractor = FixtureExtractor()
    app.state.transcriber = transcriber
    app.state.booking_extractor = extractor
    app.state.synthesizer = None

    turn_id = turn_start["turn_id"]
    with client.websocket_connect("/ws") as ws:
        ws.send_json({**turn_start, "sample_rate": sample_rate, "hands_free": True})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": turn_id}
        chunk_bytes = 2 * sample_rate // 50
        for offset in range(0, len(pcm), chunk_bytes):
            ws.send_bytes(pcm[offset:offset + chunk_bytes])
        ws.send_json({"type": "turn_end", "turn_id": turn_id, "pcm_bytes": len(pcm)})
        assert ws.receive_json()["received_bytes"] == len(pcm)
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["text"] == case["transcript"]
        draft = ws.receive_json()
        assert draft["type"] == "booking_draft"
        assert draft["turn_id"] == turn_id
        assert draft["draft"] == case["draft"]
        assert ws.receive_json()["type"] == "booking_readback"
        assert ws.receive_json() == {"type": "turn_processed", "turn_id": turn_id}

    assert transcriber.calls == 1
    assert extractor.calls == [case["transcript"]]


def test_latency_timing_reports_used_stages_and_reservation_write(client, scripted_booking):
    _, turn = scripted_booking
    app.state.transcriber.texts = iter(("Today at 7 PM for six under Priya.", "Yes."))
    with client.websocket_connect("/ws?latency_timing=1") as ws:
        turn(ws, "details")
        assert ws.receive_json()["type"] == "booking_draft"
        readback = ws.receive_json()
        assert readback["type"] == "booking_readback"
        assert readback["extraction_ms"] >= 0
        assert "reservation_write_ms" not in readback
        assert ws.receive_json()["synthesis_ms"] >= 0

        turn(ws, "confirm")
        assert ws.receive_json()["type"] == "booking_draft"
        assert ws.receive_json()["type"] == "booking_confirmation"
        outcome = ws.receive_json()
        assert outcome["status"] == "booked"
        assert "extraction_ms" not in outcome
        assert outcome["reservation_write_ms"] >= 0
        assert ws.receive_json()["synthesis_ms"] >= 0
