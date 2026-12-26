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

def test_confirmation_candidate_invalidated_by_resumed_pcm(monkeypatch):
    async def check():
        async def hold(self):
            await asyncio.Event().wait()
        monkeypatch.setattr(transcription.DeepgramLiveTurn, "_run", hold)
        turn = transcription.DeepgramLiveTurn("test", 16000)
        turn.enable_prediction(set())
        turn.feed(bytes([0, 10]) * 320)
        turn._candidate = (320, "Yes.")
        assert turn.covered_final() == "Yes."
        turn._prediction_complete = True
        turn.feed(bytes(6400))
        queued = []
        while not turn._chunks.empty():
            queued.append(turn._chunks.get_nowait())
        assert sum(isinstance(c, tuple) for c in queued) == 1
        turn.feed(bytes(6400))
        assert not any(isinstance(c, tuple) for c in list(turn._chunks._queue))
        turn.feed(bytes([0, 10]) * 320)
        assert turn.covered_final() is None
        turn.cancel()
        await asyncio.gather(turn._task, return_exceptions=True)
    asyncio.run(check())

def test_finalize_control_flushes_without_closing_capture(monkeypatch):
    async def check():
        ready = asyncio.Event()
        flushed = asyncio.Event()
        close = asyncio.Event()
        candidate = asyncio.Event()
        commands = []
        class Socket:
            async def send(self, message):
                if isinstance(message, str):
                    kind = json.loads(message)["type"]
                    commands.append(kind)
                    (flushed if kind == "Finalize" else close).set()
            async def __aiter__(self):
                yield json.dumps({"type": "Results", "is_final": False,
                    "channel": {"alternatives": [{"transcript": "Yes."}]}})
                ready.set()
                await flushed.wait()
                yield json.dumps({"type": "Results", "is_final": True, "from_finalize": True,
                    "start": 0, "duration": .22,
                    "channel": {"alternatives": [{"transcript": "Yes."}]}})
                candidate.set()
                await close.wait()
                yield json.dumps({"type": "Results", "is_final": True,
                    "channel": {"alternatives": [{"transcript": "actually no"}]}})
        @asynccontextmanager
        async def connect(*args, **kwargs):
            yield Socket()
        monkeypatch.setattr(transcription, "connect", connect)
        turn = transcription.DeepgramLiveTurn("test", 16000)
        turn.enable_prediction(set())
        turn.feed(bytes([0, 10]) * 320)
        await asyncio.wait_for(ready.wait(), 1)
        turn.feed(bytes(6400))
        await asyncio.wait_for(candidate.wait(), 1)
        assert commands == ["Finalize"]
        assert turn.covered_final() == "Yes."
        turn.feed(bytes([0, 10]) * 320)
        assert turn.covered_final() is None
        assert await asyncio.wait_for(turn.finish(), 1) == "Yes. actually no"
        assert commands == ["Finalize", "CloseStream"]
    asyncio.run(check())
