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
