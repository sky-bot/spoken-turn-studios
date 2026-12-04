import asyncio
import struct
import wave
from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from booking_draft import BookingDraft, BookingExtractionError
from main import app
from transcription import TranscriptionError


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "")
    with TestClient(app) as client:
        app.state.booking_extractor = None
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

        async def transcribe(self, wav):
            return "Friday at seven, for four, under Priya."

    class FakeExtractor:
        async def extract(self, transcript):
            assert transcript == "Friday at seven, for four, under Priya."
            if extraction_fails:
                raise BookingExtractionError("provider failure")
            return BookingDraft(date="Friday", time="seven", party_size=4, guest_name="Priya")

    app.state.transcriber = FakeTranscriber()
    app.state.booking_extractor = FakeExtractor()

    with client.websocket_connect("/ws") as ws:
        ws.send_json(turn_start)
        assert ws.receive_json()["type"] == "turn_started"
        ws.send_bytes(bytes(2))
        ws.send_json({"type": "turn_end", "turn_id": "turn-001", "pcm_bytes": 2})
        assert ws.receive_json()["type"] == "turn_ended"
        assert ws.receive_bytes().startswith(b"RIFF")
        assert ws.receive_json()["type"] == "transcript"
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
            }


def test_transcription_failure_preserves_playback(client, turn_start):
    class FailingTranscriber:
        name = "Failing recognizer"

        async def transcribe(self, wav):
            raise TranscriptionError("provider details stay on the server")

    app.state.transcriber = FailingTranscriber()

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
        ws.send_json({**turn_start, "turn_id": "turn-002"})
        assert ws.receive_json() == {"type": "turn_started", "turn_id": "turn-002"}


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
