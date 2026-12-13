import asyncio
import json
from contextlib import asynccontextmanager

import httpx2
import pytest

from speech_synthesis import DeepgramSynthesizer, SynthesisError
from transcription import LiveTranscript


@pytest.mark.parametrize("complete", [True, False])
def test_live_transcript_waits_for_complete_turn_and_discards_interim(monkeypatch, complete):
    sent = []

    class Socket:
        async def send(self, message):
            sent.append(message)

        async def __aiter__(self):
            for text, final in [("yes", False), ("for six", True), ("actually four", True)]:
                yield json.dumps({"type": "Results", "is_final": final,
                                  "channel": {"alternatives": [{"transcript": text}]}})
            if complete:
                yield '{"type":"Metadata"}'

    @asynccontextmanager
    async def connect(url, **kwargs):
        assert "sample_rate=48000" in url
        yield Socket()

    monkeypatch.setattr("transcription.connect", connect)

    async def record():
        live = LiveTranscript("test", 48000)
        live.feed(b"ab")
        await asyncio.sleep(0)
        assert sent == [b"ab"]
        assert not live.task.done()
        live.feed(b"cd")
        result = await live.finish()
        assert sent == [b"ab", b"cd", '{"type":"CloseStream"}']
        assert result == ("for six actually four" if complete else None)

    asyncio.run(record())


@pytest.mark.parametrize("tail", [b"xy", b"x"])
def test_pcm_reassembles_split_samples_and_rejects_truncated_audio(tail):
    class Stream(httpx2.AsyncByteStream):
        async def __aiter__(self):
            yield bytes(3839)
            yield b"a"
            yield tail

    def respond(request):
        assert request.url.params["encoding"] == "linear16"
        assert request.url.params["container"] == "none"
        return httpx2.Response(200, headers={"Content-Type": "audio/l16;rate=24000"}, stream=Stream())

    async def play():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            stream = DeepgramSynthesizer(client, "test", "voice").stream_pcm("hello")
            assert await anext(stream) == bytes(3839) + b"a"
            if len(tail) == 1:
                with pytest.raises(SynthesisError):
                    await anext(stream)
            else:
                assert [chunk async for chunk in stream] == [tail]

    asyncio.run(play())
