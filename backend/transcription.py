from typing import Protocol

import httpx2


class TranscriptionError(Exception):
    """The speech-to-text provider did not return a usable result."""


class Transcriber(Protocol):
    async def transcribe(self, wav: bytes) -> str: ...


class DeepgramTranscriber:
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
