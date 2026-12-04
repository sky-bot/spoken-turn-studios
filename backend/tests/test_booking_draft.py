import asyncio
import json

import httpx2
import pytest

from booking_draft import BookingDraft, BookingExtractionError, OllamaBookingExtractor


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
        assert body["format"] == BookingDraft.model_json_schema()
        assert body["stream"] is False
        content = json.dumps({"date": "Friday", "time": "seven p.m.", "party_size": party_size, "guest_name": "Priya"})
        return httpx2.Response(200, json={"message": {"content": content}})

    async def extract():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await OllamaBookingExtractor(client, "http://ollama.test", "qwen3:4b-instruct").extract(transcript)

    if party_size == 4:
        assert asyncio.run(extract()).party_size == 4
    else:
        with pytest.raises(BookingExtractionError):
            asyncio.run(extract())
