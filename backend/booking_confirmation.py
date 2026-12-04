from dataclasses import dataclass
from typing import Literal

from booking_draft import BookingDraft

ConfirmationDecision = Literal["confirmed", "declined"]

AFFIRMATIONS = {"yes", "yes that's correct", "that's correct", "correct", "yes that is correct", "that is correct"}
DECLINES = {"no", "no that's not correct", "no that is not correct", "that's not correct", "that is not correct", "incorrect"}


def confirmation_decision(transcript: str) -> ConfirmationDecision | None:
    phrase = " ".join(transcript.casefold().replace("’", "'").replace(",", " ").split()).rstrip(".!").strip()
    if phrase in AFFIRMATIONS:
        return "confirmed"
    if phrase in DECLINES:
        return "declined"
    return None


@dataclass(frozen=True)
class BookingReadback:
    version: int
    text: str


class BookingConfirmation:
    def __init__(self) -> None:
        self.pending: BookingReadback | None = None
        self.confirmed_version: int | None = None

    def offer(self, draft: BookingDraft, version: int) -> BookingReadback | None:
        if self.confirmed_version == version or (self.pending and self.pending.version == version):
            return None
        if draft.date is None or draft.time is None or draft.party_size is None or draft.guest_name is None:
            return None
        guests = "guest" if draft.party_size == 1 else "guests"
        summary = (
            f"{draft.date} at {draft.time} for {draft.party_size} {guests}, "
            f"under {draft.guest_name}"
        )
        separator = " " if summary.endswith(".") else ". "
        self.pending = BookingReadback(version, f"{summary}{separator}Is that correct?")
        return self.pending

    def answer(
        self, readback: BookingReadback | None, version: int, decision: ConfirmationDecision
    ) -> bool:
        if readback is None or readback is not self.pending or readback.version != version:
            return False
        self.pending = None
        if decision == "confirmed":
            self.confirmed_version = version
        return True
