
import asyncio
import copy
from contextlib import asynccontextmanager
from datetime import date
from threading import Event

from booking_draft import BookingUpdate
from reservations import MockReservationService

TODAY = date(2026, 12, 7)


class ScriptedProviders:
    name = 'scripted-regression-provider'

    def __init__(self, turns):
        self.turns = copy.deepcopy(turns)
        self.transcripts = []
        self.extractions = []
        self.updates = {t['transcript']: t['update'] for t in turns if 'update' in t}
        self.block_text = None
        self.extract_started = Event()
        self.release = Event()
        self.speech_started = 0
        self.speech_cancelled = 0

    async def transcribe(self, wav):
        assert wav[:4] == b'RIFF'
        assert self.turns, 'Unexpected extra caller turn'
        text = self.turns.pop(0)['transcript']
        self.transcripts.append(text)
        return text

    async def extract(self, text, requested_field=None):
        self.extractions.append(text)
        if text == self.block_text:
            self.extract_started.set()
            while not self.release.is_set():
                await asyncio.sleep(0.005)
        assert text in self.updates, f'Unexpected extraction: {text}'
        return BookingUpdate.model_validate(self.updates[text])

    async def stream_pcm(self, text):
        # Silent PCM tests the real playback lifecycle without a speech API.
        self.speech_started += 1
        finished = False
        try:
            for _ in range(30):
                yield bytes(9600)  # 200 ms at 24 kHz, mono linear16
                await asyncio.sleep(0.1)
            finished = True
        finally:
            if not finished:
                self.speech_cancelled += 1


def install(monkeypatch, main, providers, speech=False):
    @asynccontextmanager
    async def transcriber():
        yield providers

    @asynccontextmanager
    async def extractor():
        yield providers

    @asynccontextmanager
    async def synthesizer():
        yield providers if speech else None

    monkeypatch.setattr(main, 'configured_transcriber', transcriber)
    monkeypatch.setattr(main, 'configured_booking_extractor', extractor)
    monkeypatch.setattr(main, 'configured_synthesizer', synthesizer)
    monkeypatch.setattr(main, 'configured_reservation_service', lambda: MockReservationService(lambda: TODAY))
