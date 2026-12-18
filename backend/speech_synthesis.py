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
        url = "wss://api.deepgram.com/v1/speak?" + urlencode({
            "model": self._model, "encoding": "linear16", "sample_rate": 24000,
        })
        try:
            async with connect(url, additional_headers={"Authorization": f"Token {self._api_key}"}) as socket:
                await socket.send(json.dumps({"type": "Speak", "text": text}))
                await socket.send(json.dumps({"type": "Flush"}))
                async for message in socket:
                    if isinstance(message, bytes):
                        if message:
                            yield message
                    elif json.loads(message).get("type") == "Flushed":
                        break
        except Exception as exc:
            raise SynthesisError("Deepgram streaming synthesis failed") from exc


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
