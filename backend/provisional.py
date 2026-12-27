"""One speculative request per turn. Only the final transcript can publish it."""
import asyncio
import re

from booking_draft import BookingExtractionError, BookingUpdate


def normalized(text):
    return " ".join(text.casefold().split()).rstrip(".!")


def party_correction(text):
    numbers = "one two three four five six seven eight nine ten eleven twelve".split()
    match = re.fullmatch(r"(?:actually,? )?make that ([a-z]+|[1-9]\d?)(?: guests?)?", normalized(text))
    if not match:
        return None
    value = match[1]
    if value not in numbers and not value.isdigit():
        return None
    size = int(value) if value.isdigit() else numbers.index(value) + 1
    return BookingUpdate(date=None, time=None, party_size=size, guest_name=None, unclear_fields=[])


class Provisional:
    def __init__(self, extractor, fields, timing):
        self.extractor = extractor
        self.fields = fields
        self.timing = timing
        self.key = None
        self.task = None
        self.on_ready = None

    def cancel(self):
        if self.task is not None:
            self.task.cancel()
            self.task = None

    def revise(self, text, eligible):
        key = normalized(text)
        if key == self.key:
            return
        self.cancel()
        self.key = key
        if eligible and not self.timing.get("speculative_calls"):
            self.task = asyncio.create_task(self.prepare(text))

    async def prepare(self, text):
        await asyncio.sleep(0.1)
        if "turn_end" in self.timing:
            return None
        self.timing["speculative_calls"] = 1
        try:
            async with asyncio.timeout(8):
                result = await self.extractor.extract(text, self.fields)
                if self.on_ready is not None:
                    self.on_ready(text, result)
                return result
        except (BookingExtractionError, TimeoutError):
            return None

    async def resolve(self, text):
        if self.task is None or self.key != normalized(text):
            self.cancel()
            return None
        # Bound the remaining wait once the final transcript is available.
        try:
            async with asyncio.timeout(1.5):
                result = await self.task
        except TimeoutError:
            self.cancel()
            return None
        self.timing["hit"] = result is not None
        return result
