import struct
import wave
from io import BytesIO

import pytest

from wav_encoder import encode_wav


@pytest.mark.parametrize("sample_rate", [44100, 48000])
def test_encode_wav_preserves_format_and_samples(sample_rate):
    samples = (-32768, -1234, 0, 1234, 32767)
    pcm = struct.pack("<5h", *samples)

    wav_bytes = encode_wav(pcm, sample_rate)

    assert wav_bytes.endswith(pcm)
    with wave.open(BytesIO(wav_bytes), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == sample_rate
        assert wav.getnframes() == len(samples)
        assert struct.unpack("=5h", wav.readframes(len(samples))) == samples


def test_encode_wav_preserves_full_chunk_and_short_tail():
    samples = (1200,) * 960 + (-600,) * 64
    pcm = struct.pack("<1024h", *samples)

    with wave.open(BytesIO(encode_wav(pcm, 48000)), "rb") as wav:
        assert wav.getnframes() == 1024
        assert wav.readframes(960) == struct.pack("=960h", *samples[:960])
        assert wav.readframes(64) == struct.pack("=64h", *samples[960:])
        assert wav.readframes(1) == b""


def test_encode_wav_returns_valid_header_for_empty_recording():
    with wave.open(BytesIO(encode_wav(b"", 48000)), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (
            1,
            2,
            48000,
        )
        assert wav.getnframes() == 0
        assert wav.readframes(1) == b""


def test_encode_wav_rejects_incomplete_sample():
    with pytest.raises(ValueError, match="whole 16-bit samples"):
        encode_wav(b"\x00", 48000)


@pytest.mark.parametrize("sample_rate", [0, -1, 2**31])
def test_encode_wav_rejects_sample_rates_outside_header_range(sample_rate):
    with pytest.raises(ValueError, match="outside the WAV header range"):
        encode_wav(b"", sample_rate)
