"""Regenerate the synthetic correction clips using the configured speech voice."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from speech_synthesis import configured_synthesizer
from wav_encoder import encode_wav

CLIPS = {"party.wav": "Actually, make that six guests.",
         "time.wav": "Actually, change the time to eight PM."}


async def main():
    output = ROOT / "tests/fixtures/deterministic"
    output.mkdir(exist_ok=True)
    async with configured_synthesizer() as synth:
        if synth is None:
            raise RuntimeError("Configure the speech provider before generating fixtures")
        for name, text in CLIPS.items():
            pcm = b"".join([chunk async for chunk in synth.stream_pcm(text)])
            (output / name).write_bytes(encode_wav(bytes(12000) + pcm + bytes(72000), 24000))
            print(name)


if __name__ == "__main__":
    asyncio.run(main())
