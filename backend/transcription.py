import asyncio
import logging
import re
import time
import os
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Protocol

import httpx2
from websockets.asyncio.client import connect
from dotenv import dotenv_values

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


class DeepgramTranscriber:
    name = "Deepgram"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._api_key = api_key

    def start_stream(self, sample_rate: int) -> "DeepgramLiveTurn":
        return DeepgramLiveTurn(self._api_key, sample_rate)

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


def complete_answer(text: str) -> bool:
    # Keep the long pause after a bare time, date or party size.
    phrase = text.lower().strip(" .!?")
    return bool(re.fullmatch(r"yes|no|yeah|correct", phrase) or
                re.search(r"\bunder [a-z'-]+$", phrase) and
                not phrase.endswith((" under the", " under my", " under a")))


class DeepgramLiveTurn:
    """Feed PCM while the browser is speaking, then collect final segments."""

    def __init__(self, api_key: str, sample_rate: int) -> None:
        self._api_key = api_key
        self._sample_rate = sample_rate
        self.predict_end = False
        self._received = 0
        self._last_voice = 0
        self._candidate: tuple[int, str] | None = None
        self._prediction_complete = False
        self._finalize_voice = -1
        self.on_revision = None
        self.proposal = None
        self.started = time.perf_counter()
        self.timings = {}
        self._chunks: asyncio.Queue[bytes | tuple[str, int] | None] = asyncio.Queue()
        self._task = asyncio.create_task(self._run())

    def enable_prediction(self, pending) -> None:
        # Called synchronously before the stream task first runs.
        self.predict_end = True
        self._pending = pending

    def mark(self, event: str) -> None:
        self.timings[event] = round((time.perf_counter() - self.started) * 1000, 1)

    def feed(self, pcm: bytes) -> None:
        if pcm:
            if self.predict_end:
                # PCM arrives in 20 ms frames. Be more conservative than the
                # browser VAD: even a quiet peak can invalidate an early final.
                samples = memoryview(pcm).cast("h")
                self._received += len(samples)
                if max(samples) > 160 or min(samples) < -160:
                    self._last_voice = self._received
            self._chunks.put_nowait(pcm)
            if (self.predict_end and self._prediction_complete and self._last_voice > 0
                    and self._received - self._last_voice >= self._sample_rate * .18
                    and self._finalize_voice != self._last_voice):
                self._finalize_voice = self._last_voice
                self._chunks.put_nowait(("Finalize", self._received))

    def covered_final(self) -> str | None:
        if self._candidate is None:
            return None
        covered, text = self._candidate
        if 0 < self._last_voice <= covered and complete_answer(text):
            return text
        return None

    async def finish(self) -> str:
        self.mark("turn_end")
        candidate = self.covered_final()
        if candidate and not self._task.done():
            self.mark("early_final")
            self._task.cancel()
            # The WebSocket close handshake can take another round trip.
            # The call owns this task until cleanup completes.
            cleanup = asyncio.create_task(self._finish_close())
            self._pending.add(cleanup)
            cleanup.add_done_callback(self._pending.discard)
            return candidate
        self._chunks.put_nowait(None)
        try:
            async with asyncio.timeout(8):
                return await self._task
        except Exception as exc:
            raise TranscriptionError("Live transcription failed") from exc

    async def _finish_close(self) -> None:
        await asyncio.gather(self._task, return_exceptions=True)

    def cancel(self) -> None:
        if self.proposal:
            self.proposal.cancel()
        self._task.cancel()

    async def _run(self) -> str:
        endpointing = "120" if self.predict_end else "false"
        url = ("wss://api.deepgram.com/v1/listen?model=nova-3&language=en"
               f"&smart_format=true&encoding=linear16&sample_rate={self._sample_rate}"
               f"&channels=1&interim_results=true&endpointing={endpointing}")
        finals: list[str] = []
        interim = ""
        async with connect(url, additional_headers={"Authorization": f"Token {self._api_key}"}) as socket:
            self.mark("open")

            async def send_audio() -> None:
                while (chunk := await self._chunks.get()) is not None:
                    if isinstance(chunk, tuple):
                        if self._last_voice <= chunk[1] and self._prediction_complete:
                            await socket.send(json.dumps({"type": "Finalize"}))
                            self.mark("finalize_sent")
                        continue
                    await socket.send(chunk)
                    self.mark("last_pcm")
                await socket.send(json.dumps({"type": "CloseStream"}))

                self.mark("close_sent")

            sender = asyncio.create_task(send_audio())
            try:
                async for raw in socket:
                    if not isinstance(raw, str):
                        continue
                    message = json.loads(raw)
                    if message.get("type") == "Metadata":
                        self.mark("metadata")
                    if message.get("type") != "Results":
                        continue
                    text = message.get("channel", {}).get("alternatives", [{}])[0].get("transcript", "").strip()
                    if message.get("is_final"):
                        self.mark("last_final")
                        if text:
                            finals.append(text)
                        interim = ""
                    else:
                        interim = text
                    if self.predict_end:
                        if text:
                            self._candidate = None
                        if message.get("is_final") and (message.get("speech_final") or message.get("from_finalize")) and finals:
                            end = message.get("start", 0) + message.get("duration", 0)
                            self._candidate = (min(self._received, round(end * self._sample_rate)), " ".join(finals))
                            self.mark("candidate")
                    self._prediction_complete = complete_answer(" ".join([*finals, interim]).strip())
                    if self.on_revision and "turn_end" not in self.timings:
                        await self.on_revision(" ".join([*finals, interim]).strip())
                self.mark("closed")
                await sender
            finally:
                sender.cancel()
                await asyncio.gather(sender, return_exceptions=True)
        return " ".join([*finals, *([interim] if interim else [])]).strip()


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
