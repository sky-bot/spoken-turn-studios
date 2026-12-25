import asyncio
import time
import os
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

import httpx2
from websockets.asyncio.client import connect
from dotenv import dotenv_values


class SynthesisError(Exception):
    """The speech provider did not return usable audio."""


class SpeechSynthesizer(Protocol):
    async def synthesize_mp3(self, text: str) -> bytes: ...

    def stream_pcm(self, text: str) -> AsyncIterator[bytes]: ...


class DeepgramSynthesizer:
    def __init__(self, client: httpx2.AsyncClient, api_key: str, model: str) -> None:
        self._client = client
        self._api_key = api_key
        self._model = model
        self.lead = None

    def prepare_lead(self):
        # Only a constant phrase is shared between calls, never caller data.
        if self.lead is None or (self.lead.done() and not self.lead.cancelled() and not self.lead.result()):
            self.lead = asyncio.create_task(self._lead_audio())
        return self.lead

    async def _lead_audio(self):
        try:
            async with asyncio.timeout(8):
                return b"".join([part async for part in self.stream_pcm("Let me check those details.")])
        except (TimeoutError, SynthesisError):
            return b""

    async def synthesize_mp3(self, text: str) -> bytes:
        try:
            response = await self._client.post(
                "https://api.deepgram.com/v1/speak",
                params={"model": self._model, "encoding": "mp3"},
                headers={"Authorization": f"Token {self._api_key}"},
                json={"text": text},
            )
            response.raise_for_status()
        except httpx2.HTTPError:
            raise SynthesisError("Deepgram synthesis request failed") from None
        if not response.content or not response.headers.get("content-type", "").startswith("audio/mpeg"):
            raise SynthesisError("Deepgram returned invalid audio")
        return response.content

    async def stream_mp3(self, text: str) -> AsyncIterator[bytes]:
        try:
            async with self._client.stream(
                "POST", "https://api.deepgram.com/v1/speak",
                params={"model": self._model, "encoding": "mp3"},
                headers={"Authorization": f"Token {self._api_key}"},
                json={"text": text},
            ) as response:
                response.raise_for_status()
                if not response.headers.get("content-type", "").startswith("audio/mpeg"):
                    raise SynthesisError("Deepgram returned invalid audio")
                async for chunk in response.aiter_bytes():
                    if chunk:
                        yield chunk
        except httpx2.HTTPError:
            raise SynthesisError("Deepgram synthesis request failed") from None

    async def stream_pcm(self, text: str) -> AsyncIterator[bytes]:
        session = self.call_session()
        try:
            async for chunk in session.stream_pcm(text):
                yield chunk
        finally:
            await session.close()

    def call_session(self):
        return SpeechSession(self._model, self._api_key)


class SpeechSession:
    """Only a fully flushed socket may be borrowed by the next reply."""

    def __init__(self, model: str, key: str):
        self.url = "wss://api.deepgram.com/v1/speak?" + urlencode({
            "model": model, "encoding": "linear16", "sample_rate": 24000,
        })
        self.headers = {"Authorization": f"Token {key}"}
        self.idle = None
        self.expiry = None
        self.warming = None
        self.prepared_ms = None
        self.timings = {}

    def preconnect(self):
        if self.idle is None and (self.warming is None or self.warming.done()):
            self.warming = asyncio.create_task(self._prepare())

    async def _prepare(self):
        start = time.perf_counter()
        try:
            socket = await connect(self.url, additional_headers=self.headers,
                                   open_timeout=3, close_timeout=1)
        except Exception:
            # A failed handshake must not prevent on-demand synthesis.
            return
        if self.idle is not None:
            await socket.close()
            return
        self.prepared_ms = round((time.perf_counter() - start) * 1000, 1)
        self.park(socket)

    def park(self, socket):
        self.idle = socket
        self.expiry = asyncio.get_running_loop().call_later(
            30, lambda: asyncio.create_task(self.close()))

    def take(self):
        if self.expiry:
            self.expiry.cancel()
        socket, self.idle = self.idle, None
        return socket

    async def close(self):
        if self.warming is not None:
            self.warming.cancel()
            await asyncio.gather(self.warming, return_exceptions=True)
            self.warming = None
        self.prepared_ms = None
        socket = self.take()
        if socket is not None:
            await socket.close()

    async def stream_pcm(self, text: str) -> AsyncIterator[bytes]:
        if self.warming is not None:
            await asyncio.shield(self.warming)
            self.warming = None
        socket = self.take()
        self.timings = {"reused": socket is not None and self.prepared_ms is None}
        if self.prepared_ms is not None:
            self.timings["preconnect_ms"] = self.prepared_ms
            self.prepared_ms = None
        emitted = False
        for attempt in range(2):
            try:
                if socket is None:
                    start = time.perf_counter()
                    socket = await connect(self.url, additional_headers=self.headers, close_timeout=1)
                    self.timings["open_ms"] = round((time.perf_counter() - start) * 1000, 1)
                await socket.send(json.dumps({"type": "Speak", "text": text}))
                await socket.send(json.dumps({"type": "Flush"}))
                async for message in socket:
                    if isinstance(message, bytes):
                        if message:
                            emitted = True
                            yield message
                    elif json.loads(message).get("type") == "Flushed" and emitted:
                        self.park(socket)
                        socket = None
                        return
                raise SynthesisError("Missing speech flush")
            except Exception as exc:
                if emitted or attempt or not (self.timings["reused"] or "preconnect_ms" in self.timings):
                    raise SynthesisError("Deepgram streaming synthesis failed") from exc
                self.timings["retry"] = True
            finally:
                if socket is not None:
                    await socket.close()
                    socket = None


@asynccontextmanager
async def configured_synthesizer() -> AsyncIterator[SpeechSynthesizer | None]:
    config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
    api_key = (os.environ.get("DEEPGRAM_API_KEY", config.get("DEEPGRAM_API_KEY")) or "").strip()
    model = (os.environ.get("DEEPGRAM_TTS_MODEL", config.get("DEEPGRAM_TTS_MODEL", "aura-2-thalia-en")) or "").strip()
    if not api_key or not model:
        yield None
        return

    async with httpx2.AsyncClient(timeout=10.0) as client:
        yield DeepgramSynthesizer(client, api_key, model)
