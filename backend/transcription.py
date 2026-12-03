import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

import httpx2
from dotenv import dotenv_values


class TranscriptionError(Exception):
    """The speech-to-text provider did not return a usable result."""


class Transcriber(Protocol):
    @property
    def name(self) -> str: ...

    async def transcribe(self, wav: bytes) -> str: ...


class DeepgramTranscriber:
    name = "Deepgram"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key

    async def transcribe(self, wav: bytes) -> str:
        try:
            response = await self._client.post(
                "https://api.deepgram.com/v1/listen",
                params={"model": "nova-3", "language": "en", "smart_format": "true"},
                headers={
                    "Authorization": f"Token {self._api_key}",
                    "Content-Type": "audio/wav",
                },
                content=wav,
            )
            response.raise_for_status()
        except httpx2.HTTPError:
            raise TranscriptionError("Deepgram request failed") from None

        try:
            transcript = response.json()["results"]["channels"][0]["alternatives"][0]["transcript"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise TranscriptionError("Invalid Deepgram transcript response") from None
        if not isinstance(transcript, str):
            raise TranscriptionError("Invalid Deepgram transcript response")
        return transcript.strip()


@asynccontextmanager
async def configured_transcriber() -> AsyncIterator[Transcriber | None]:
    api_key = os.environ.get("DEEPGRAM_API_KEY")
    if api_key is None:
        config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
        api_key = config.get("DEEPGRAM_API_KEY")

    if not api_key or not api_key.strip():
        yield None
        return

    async with httpx2.AsyncClient(timeout=10.0) as client:
        yield DeepgramTranscriber(client, api_key.strip())
