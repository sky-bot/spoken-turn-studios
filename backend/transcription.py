import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

import httpx2
from dotenv import dotenv_values
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

logger = logging.getLogger(__name__)
ATTEMPT_TIMEOUT_SECONDS = 12
TRANSCRIPTION_TIMEOUT_SECONDS = 25
RETRYABLE_HTTP_STATUSES = {408, 500, 502, 503, 504}


class TranscriptionError(Exception):
    """The speech-to-text provider did not return a usable result."""


class Transcriber(Protocol):
    @property
    def name(self) -> str: ...

    async def transcribe(self, wav: bytes) -> str: ...


class LiveTranscript:
    """One bounded, speculative stream. Only a validated turn_end can consume it."""

    def __init__(self, key: str, rate: int):
        self._audio: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=250)
        self.task = asyncio.create_task(self._run(key, rate))

    def feed(self, chunk: bytes | None) -> None:
        if not self.task.done():
            try:
                self._audio.put_nowait(chunk)
            except asyncio.QueueFull:
                self.task.cancel()

    async def finish(self) -> str | None:
        self.feed(None)
        done, _ = await asyncio.wait([self.task], timeout=3)
        if not done:
            self.task.cancel()
            return None
        return None if self.task.cancelled() else self.task.result()

    async def _run(self, key: str, rate: int) -> str | None:
        url = ("wss://api.deepgram.com/v1/listen?model=nova-3&language=en&smart_format=true"
               f"&encoding=linear16&sample_rate={rate}&channels=1&endpointing=false")
        try:
            async with connect(url, additional_headers={"Authorization": f"Token {key}"},
                               open_timeout=5, close_timeout=1) as ws:
                while (chunk := await self._audio.get()) is not None:
                    if chunk:
                        await ws.send(chunk)
                await ws.send('{"type":"CloseStream"}')
                parts = []
                async for message in ws:
                    event = json.loads(message)
                    if event.get("type") == "Error":
                        return None
                    if event.get("type") == "Metadata":
                        return " ".join(parts).strip() or None
                    if event.get("type") == "Results" and event.get("is_final"):
                        text = event["channel"]["alternatives"][0]["transcript"]
                        if text:
                            parts.append(text)
        except (OSError, WebSocketException, ValueError, KeyError, IndexError, TypeError, AttributeError):
            logger.warning("Live transcription unavailable, retrying with completed WAV")
        return None


class DeepgramTranscriber:
    name = "Deepgram"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key

    def start_stream(self, rate: int) -> LiveTranscript:
        return LiveTranscript(self._api_key, rate)

    async def transcribe(self, wav: bytes) -> str:
        response = await self._request(wav)

        try:
            transcript = response.json()["results"]["channels"][0]["alternatives"][0]["transcript"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise TranscriptionError("Invalid Deepgram transcript response") from None
        if not isinstance(transcript, str):
            raise TranscriptionError("Invalid Deepgram transcript response")
        return transcript.strip()

    async def _request(self, wav: bytes) -> httpx2.Response:
        for attempt in (1, 2):
            try:
                async with asyncio.timeout(ATTEMPT_TIMEOUT_SECONDS):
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
                return response
            except httpx2.HTTPStatusError as exc:
                status = exc.response.status_code
                logger.warning("Deepgram transcription attempt %s failed with HTTP %s", attempt, status)
                if status not in RETRYABLE_HTTP_STATUSES:
                    raise TranscriptionError("Deepgram rejected the transcription request") from None
            except (TimeoutError, httpx2.TimeoutException, httpx2.NetworkError, httpx2.RemoteProtocolError) as exc:
                logger.warning("Deepgram transcription attempt %s failed with %s", attempt, type(exc).__name__)
            except httpx2.HTTPError:
                raise TranscriptionError("Deepgram request failed") from None
            if attempt == 1:
                await asyncio.sleep(0.25)
        raise TranscriptionError("Deepgram transcription failed after retrying")


@asynccontextmanager
async def configured_transcriber() -> AsyncIterator[Transcriber | None]:
    api_key = os.environ.get("DEEPGRAM_API_KEY")
    if api_key is None:
        config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
        api_key = config.get("DEEPGRAM_API_KEY")

    if not api_key or not api_key.strip():
        yield None
        return

    async with httpx2.AsyncClient(timeout=ATTEMPT_TIMEOUT_SECONDS) as client:
        yield DeepgramTranscriber(client, api_key.strip())
