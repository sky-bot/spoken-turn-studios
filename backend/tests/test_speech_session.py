import asyncio

import speech_synthesis as speech


def test_only_flushed_speech_is_reused(monkeypatch):
    sockets = []

    class Socket:
        closed = False

        async def send(self, data):
            if self.closed:
                raise OSError()

        async def close(self):
            self.closed = True

        async def __aiter__(self):
            yield b"ab"
            yield '{"type":"Flushed"}'

    async def connect(*args, **kwargs):
        socket = Socket()
        sockets.append(socket)
        return socket

    async def check():
        session = speech.SpeechSession("voice", "test")
        session.preconnect()
        session.preconnect()
        await asyncio.sleep(0)
        assert len(sockets) == 1
        for _ in range(2):
            assert [chunk async for chunk in session.stream_pcm("hello")] == [b"ab"]
        assert len(sockets) == 1
        await sockets[0].close()
        assert [chunk async for chunk in session.stream_pcm("retry")] == [b"ab"]
        assert len(sockets) == 2
        stream = session.stream_pcm("interrupt")
        await anext(stream)
        await stream.aclose()
        assert sockets[-1].closed
        assert [chunk async for chunk in session.stream_pcm("next")] == [b"ab"]
        assert len(sockets) == 3
        await session.close()
        assert all(socket.closed for socket in sockets)

    monkeypatch.setattr(speech, "connect", connect)
    asyncio.run(check())
