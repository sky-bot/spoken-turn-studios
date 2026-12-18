"""Compare live Deepgram handoffs with the previous completed-file paths.

Run from the repository root after setting backend/.env:
    python backend/benchmarks/streaming_voice.py
"""

import asyncio
import json
import os
import statistics
import sys
import time
import wave
from urllib.parse import urlencode
from pathlib import Path

import httpx2
from dotenv import dotenv_values
from websockets.asyncio.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transcription import DeepgramTranscriber  # noqa: E402
from speech_synthesis import DeepgramSynthesizer  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/fixtures/latency/follow-up.wav"
READBACK = "Tomorrow at 7 PM for 6 guests, under Priya. Is that correct? Please say yes or no."


async def websocket_tts(key: str) -> tuple[int, int, int]:
    url = "wss://api.deepgram.com/v1/speak?" + urlencode({
        "model": "aura-2-thalia-en", "encoding": "linear16", "sample_rate": 24000,
    })
    started = time.perf_counter()
    first = None
    received = 0
    async with connect(url, additional_headers={"Authorization": f"Token {key}"}) as socket:
        await socket.send(json.dumps({"type": "Speak", "text": READBACK}))
        await socket.send(json.dumps({"type": "Flush"}))
        async for message in socket:
            if isinstance(message, bytes):
                received += len(message)
                if first is None:
                    first = (time.perf_counter() - started) * 1000
            elif json.loads(message).get("type") == "Flushed":
                break
    return round(first or 0), round((time.perf_counter() - started) * 1000), received


async def main() -> None:
    config = dotenv_values(ROOT / "backend/.env", interpolate=False)
    key = os.getenv("DEEPGRAM_API_KEY") or config.get("DEEPGRAM_API_KEY")
    if not key:
        raise SystemExit("Set DEEPGRAM_API_KEY before benchmarking")
    with wave.open(str(FIXTURE), "rb") as source:
        rate = source.getframerate()
        frames = source.readframes(source.getnframes())
    wav = FIXTURE.read_bytes()
    results = []
    async with httpx2.AsyncClient(timeout=15) as client:
        stt = DeepgramTranscriber(client, key)
        tts = DeepgramSynthesizer(client, key, "aura-2-thalia-en")
        for index in range(6):
            live = stt.start_stream(rate)
            chunk_size = rate // 10 * 2
            for start in range(0, len(frames), chunk_size):
                live.feed(frames[start:start + chunk_size])
                await asyncio.sleep(0.1)
            ended = time.perf_counter()
            live_text = await live.finish()
            live_ms = (time.perf_counter() - ended) * 1000
            started = time.perf_counter()
            batch_text = await stt.transcribe(wav)
            batch_ms = (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            first_ms = None
            chunks = []
            async for chunk in tts.stream_mp3(READBACK):
                if first_ms is None:
                    first_ms = (time.perf_counter() - started) * 1000
                chunks.append(chunk)
            streamed_full_ms = (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            batch_audio = await tts.synthesize_mp3(READBACK)
            batch_full_ms = (time.perf_counter() - started) * 1000
            websocket_first_ms, websocket_full_ms, websocket_bytes = await websocket_tts(key)
            if not live_text or not batch_text or not b"".join(chunks) or not batch_audio:
                raise RuntimeError("Provider returned empty result")
            results.append({
                "trial": index, "live_stt_after_end_ms": round(live_ms),
                "batch_stt_after_end_ms": round(batch_ms),
                "tts_first_chunk_ms": round(first_ms or 0),
                "tts_stream_full_ms": round(streamed_full_ms),
                "tts_batch_full_ms": round(batch_full_ms),
                "tts_websocket_first_ms": websocket_first_ms,
                "tts_websocket_full_ms": websocket_full_ms,
                "tts_websocket_bytes": websocket_bytes,
                "live_transcript": live_text, "batch_transcript": batch_text,
            })
            print(json.dumps(results[-1]), flush=True)
    measured = results[1:]
    summary = {key: round(statistics.median(row[key] for row in measured)) for key in (
        "live_stt_after_end_ms", "batch_stt_after_end_ms", "tts_first_chunk_ms",
        "tts_stream_full_ms", "tts_batch_full_ms", "tts_websocket_first_ms", "tts_websocket_full_ms",
    )}
    print(json.dumps({"warm_medians_ms": summary, "warm_trials": len(measured)}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
