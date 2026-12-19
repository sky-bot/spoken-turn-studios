import asyncio
import json
from contextlib import asynccontextmanager

import transcription


def test_close_timing_preserves_multiple_final_segments(monkeypatch):
    async def check():
        sent = asyncio.Event()

        class Socket:
            async def send(self, message):
                if isinstance(message, str):
                    assert json.loads(message)["type"] == "CloseStream"
                    sent.set()

            async def __aiter__(self):
                await sent.wait()
                for text in ("Tomorrow", "for four"):
                    yield json.dumps({"type": "Results", "is_final": True,
                                      "channel": {"alternatives": [{"transcript": text}]}})
                yield json.dumps({"type": "Metadata"})

        @asynccontextmanager
        async def connect(*args, **kwargs):
            yield Socket()

        monkeypatch.setattr(transcription, "connect", connect)
        turn = transcription.DeepgramLiveTurn("test", 16000)
        turn.feed(bytes(100))
        assert await turn.finish() == "Tomorrow for four"
        times = turn.timings
        assert times["open"] <= times["last_pcm"] <= times["close_sent"]
        assert times["turn_end"] <= times["close_sent"] <= times["last_final"]
        assert times["last_final"] <= times["metadata"] <= times["closed"]

    asyncio.run(check())


def test_predictive_final_requires_coverage_and_does_not_wait_for_socket_close(monkeypatch):
    async def check(resume=False, partial=False):
        received = asyncio.Event()
        closing = asyncio.Event()
        release = asyncio.Event()
        closed = asyncio.Event()

        class Socket:
            async def send(self, message):
                if isinstance(message, str):
                    closed.set()

            async def __aiter__(self):
                yield json.dumps({
                    "type": "Results", "is_final": True, "speech_final": True,
                    "start": 0, "duration": 0.01 if partial else 0.02,
                    "channel": {"alternatives": [{"transcript": "Tomorrow for six under Priya"}]},
                })
                received.set()
                await closed.wait()
                if resume:
                    yield json.dumps({"type": "Results", "is_final": True,
                                      "channel": {"alternatives": [{"transcript": "actually four"}]}})

        @asynccontextmanager
        async def connect(url, **kwargs):
            assert "endpointing=120" in url
            try:
                yield Socket()
            finally:
                closing.set()
                await release.wait()

        monkeypatch.setattr(transcription, "connect", connect)
        pending = set()
        turn = transcription.DeepgramLiveTurn("test", 16000)
        turn.enable_prediction(pending)
        speech = bytes([0, 10]) * 320
        turn.feed(speech)
        await asyncio.wait_for(received.wait(), 1)
        turn.feed(speech if resume else bytes(640))
        if resume or partial:
            assert turn.covered_final() is None
            release.set()
            text = await asyncio.wait_for(turn.finish(), 1)
            assert closed.is_set()
            assert "early_final" not in turn.timings
            if resume:
                assert text.endswith("actually four")
        else:
            assert await asyncio.wait_for(turn.finish(), 1) == "Tomorrow for six under Priya"
            await asyncio.wait_for(closing.wait(), 1)
            assert pending
            release.set()
            await asyncio.gather(*pending)
            assert not pending

    asyncio.run(check())
    asyncio.run(check(resume=True))
    asyncio.run(check(partial=True))
