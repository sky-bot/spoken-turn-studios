import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

import httpx2
from dotenv import dotenv_values


class SynthesisError(Exception):
    """The speech provider did not return usable audio."""


class SpeechSynthesizer(Protocol):
    async def synthesize_mp3(self, text: str) -> bytes: ...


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
