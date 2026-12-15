import asyncio
import json

import httpx2
import pytest

from booking_draft import BookingDraft, BookingDraftSession, BookingExtractionError, BookingUpdate, OllamaBookingExtractor, OpenAIBookingExtractor, OPENAI_BOOKING_SCHEMA


@pytest.mark.parametrize(
    ("spoken_time", "expected"),
    [
        ("seven", None),
        ("evening", None),
        ("seven in the evening", "seven in the evening"),
        ("7:30 p.m.", "7:30 p.m."),
        ("19:30", "19:30"),
        ("noon", "noon"),
    ],
)
def test_grounding_preserves_spoken_details_only(spoken_time, expected):
    transcript = f"Friday at {spoken_time}, for four, under Priya."
    proposed = BookingDraft(date="Saturday", time=spoken_time, party_size=4, guest_name="Priya")
    assert proposed.grounded_in(transcript).model_dump() == {
        "date": None, "time": expected, "party_size": 4, "guest_name": "Priya",
    }


@pytest.mark.parametrize("party_size", [4, "4", 0])
def test_ollama_uses_schema_and_validates_response(party_size):
    transcript = "Friday at seven p.m. for four under Priya."

    def respond(request):
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        assert body["model"] == "qwen3:4b-instruct"
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][1] == {"role": "user", "content": transcript}
        assert body["format"] == BookingUpdate.model_json_schema()
        assert body["stream"] is False
        content = json.dumps({
            "date": "Friday", "time": "seven p.m.", "party_size": party_size,
            "guest_name": "Priya", "unclear_fields": [],
        })
        return httpx2.Response(200, json={"message": {"content": content}})

    async def extract():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await OllamaBookingExtractor(client, "http://ollama.test", "qwen3:4b-instruct").extract(transcript)

    if party_size == 4:
        assert asyncio.run(extract()).party_size == 4
    else:
        with pytest.raises(BookingExtractionError):
            asyncio.run(extract())


def test_version_changes_only_when_the_draft_changes():
    session = BookingDraftSession()
    proposed = BookingUpdate(date=None, time="7 PM", party_size=None, guest_name=None, unclear_fields=[])
    session.apply(proposed, "At 7 PM.")
    session.apply(proposed, "At 7 PM.")
    session.apply(proposed, "Thank you.")
    assert session.version == 1
    assert session.draft.time == "7 PM"

    correction = proposed.model_copy(update={"time": None, "unclear_fields": ["time"]})
    session.apply(correction, "Change the time to eight.")
    assert session.version == 2
    assert session.draft.time is None


def test_openai_extracts_with_server_key_and_strict_schema():
    transcript = "Tomorrow at 7 PM for four under Priya."

    def respond(request):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-server-key"
        body = json.loads(request.content)
        assert body["model"] == "gpt-6-luna"
        assert body["messages"][1]["content"] == transcript
        assert body["reasoning_effort"] == "none"
        assert body["response_format"]["json_schema"]["schema"] == OPENAI_BOOKING_SCHEMA
        content = json.dumps({
            "date": "Tomorrow", "time": "7 PM", "party_size": 4,
            "guest_name": "Priya", "unclear_fields": [],
        })
        return httpx2.Response(200, json={"choices": [{"message": {"content": content}}]})

    async def extract():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await OpenAIBookingExtractor(client, "test-server-key", "gpt-6-luna").extract(transcript)

    assert asyncio.run(extract()).party_size == 4


def test_openai_rejects_invalid_draft():
    def respond(request):
        return httpx2.Response(200, json={"choices": [{"message": {"content": '{"party_size": "four"}'}}]})

    async def extract():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await OpenAIBookingExtractor(client, "test-server-key", "gpt-6-luna").extract("For four")

    with pytest.raises(BookingExtractionError):
        asyncio.run(extract())
