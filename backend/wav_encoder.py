import sys
import wave
from array import array
from io import BytesIO

SAMPLE_WIDTH = 2
MAX_WAV_SAMPLE_RATE = 0xFFFFFFFF // SAMPLE_WIDTH


def encode_wav(pcm: bytes, sample_rate: int) -> bytes:
    """Wrap mono signed 16-bit little-endian PCM in an in-memory WAV."""
    if len(pcm) % SAMPLE_WIDTH:
        raise ValueError("PCM must contain whole 16-bit samples")
    # The WAV header stores the byte rate as an unsigned 32-bit integer.
    if not 0 < sample_rate <= MAX_WAV_SAMPLE_RATE:
        raise ValueError("Sample rate is outside the WAV header range")

    # wave.writeframes expects native byte order and writes little-endian WAV.
    if sys.byteorder == "big":
        samples = array("h")
        samples.frombytes(pcm)
        samples.byteswap()
        pcm = samples.tobytes()

    with BytesIO() as buffer:
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(SAMPLE_WIDTH)
            wav.setframerate(sample_rate)
            wav.writeframes(pcm)
        return buffer.getvalue()
