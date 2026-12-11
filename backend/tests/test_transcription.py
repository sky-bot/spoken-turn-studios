import asyncio

import httpx2
import pytest

from transcription import DeepgramTranscriber, TranscriptionError
from wav_encoder import encode_wav


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"results": {"channels": [{"alternatives": [{"transcript": " Friday at seven. "}]}]}}, "Friday at seven."),
        (200, {"results": {"channels": [{"alternatives": [{"transcript": ""}]}]}}, ""),
        (200, {"results": {"channels": []}}, None),
        (401, {}, None),
    ],
)
def test_deepgram_request_and_response(status, body, expected):
    wav = encode_wav(b"\x01\x00", 48000)
    requests = []

    def respond(request):
        requests.append(request)
        assert request.method == "POST"
        assert request.url.host == "api.deepgram.com"
        assert request.url.path == "/v1/listen"
        assert request.url.params["model"] == "nova-3"
        assert request.headers["Authorization"] == "Token test-key"
        assert request.headers["Content-Type"] == "audio/wav"
        assert request.content == wav
        return httpx2.Response(status, json=body)

    async def transcribe():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await DeepgramTranscriber(client, "test-key").transcribe(wav)

    if expected is None:
        with pytest.raises(TranscriptionError):
            asyncio.run(transcribe())
    else:
        assert asyncio.run(transcribe()) == expected
    assert len(requests) == 1


@pytest.mark.parametrize("transient_failure", ["timeout", "unavailable"])
def test_deepgram_retries_a_transient_failure_once(transient_failure):
    wav = encode_wav(b"\x01\x00", 48000)
    requests = []

    async def respond(request):
        requests.append(request.content)
        if len(requests) == 1:
            if transient_failure == "timeout":
                raise httpx2.ReadTimeout("test timeout", request=request)
            return httpx2.Response(503)
        return httpx2.Response(200, json={
            "results": {"channels": [{"alternatives": [{"transcript": "Tomorrow."}]}]},
        })

    async def transcribe():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            return await DeepgramTranscriber(client, "test-key").transcribe(wav)

    assert asyncio.run(transcribe()) == "Tomorrow."
    assert requests == [wav, wav]
