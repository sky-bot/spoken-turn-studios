"""Generate synthetic caller clips for live clarification-recovery checks."""
import asyncio
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from speech_synthesis import configured_synthesizer
from wav_encoder import encode_wav

CLIPS = {
    "missing-date.wav": "At seven PM for four guests under Priya.",
    "ambiguous-time.wav": "Tomorrow at seven for four guests under Priya.",
    "date-answer.wav": "Tomorrow.",
    "time-answer.wav": "Seven PM.",
}

async def main():
    output = ROOT / "tests/fixtures/recovery"
    output.mkdir(exist_ok=True)
    async with configured_synthesizer() as synth:
        if synth is None:
            raise RuntimeError("Configure speech credentials before generating fixtures")
        for name, text in CLIPS.items():
            pcm = b"".join([part async for part in synth.stream_pcm(text)])
            (output / name).write_bytes(encode_wav(bytes(12000) + pcm + bytes(72000), 24000))
            print(name)

if __name__ == "__main__":
    asyncio.run(main())
