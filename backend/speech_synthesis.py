import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx2
from dotenv import dotenv_values


class SynthesisError(Exception):
    """The speech provider did not return usable audio."""


class SpeechSynthesizer(Protocol):
    async def synthesize_mp3(self, text: str) -> bytes: ...


class ElevenLabsSynthesizer:
    def __init__(self, client: httpx2.AsyncClient, api_key: str, voice_id: str) -> None:
        self._client = client
        self._api_key = api_key
        self._voice_id = quote(voice_id, safe="")

    async def synthesize_mp3(self, text: str) -> bytes:
        try:
            response = await self._client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{self._voice_id}/stream",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": self._api_key},
                json={
                    "text": text,
                    "model_id": "eleven_flash_v2_5",
                    "apply_text_normalization": "on",
                },
            )
            response.raise_for_status()
        except httpx2.HTTPError:
            raise SynthesisError("ElevenLabs request failed") from None
        if not response.content or not response.headers.get("content-type", "").startswith("audio/mpeg"):
            raise SynthesisError("ElevenLabs returned invalid audio")
        return response.content


@asynccontextmanager
async def configured_synthesizer() -> AsyncIterator[SpeechSynthesizer | None]:
    config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
    api_key = (os.environ.get("ELEVENLABS_API_KEY", config.get("ELEVENLABS_API_KEY")) or "").strip()
    voice_id = (os.environ.get("ELEVENLABS_VOICE_ID", config.get("ELEVENLABS_VOICE_ID")) or "").strip()
    if not api_key or not voice_id:
        yield None
        return

    async with httpx2.AsyncClient(timeout=10.0) as client:
        yield ElevenLabsSynthesizer(client, api_key, voice_id)
