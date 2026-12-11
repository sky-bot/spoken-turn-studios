from dataclasses import dataclass, field
from typing import Literal
from uuid import uuid4

from booking_dates import spoken_date
from booking_draft import BookingDraft
from reservations import ReservationRequest

ConfirmationDecision = Literal["confirmed", "declined"]

AFFIRMATIONS = {"yes", "yeah", "yep", "correct", "right", "that's correct", "that is correct",
                "that's right", "that is right", "sounds good", "that sounds good", "go ahead"}
DECLINES = {"no", "no that's not correct", "no that is not correct", "that's not correct", "that is not correct", "incorrect"}
AFFIRMATIVE_LEAD_INS = {"yes", "yeah", "yep"}
CONFIRMATION_COURTESIES = (" thank you very much", " thank you", " thanks", " please")


def confirmation_decision(transcript: str) -> ConfirmationDecision | None:
    # Match the whole turn, never a bare "yes" prefix followed by an arbitrary comment.
    normalized = transcript.casefold().replace("\u2019", "'")
    phrase = " ".join(normalized.translate(str.maketrans(",.!", "   ")).split())
    for courtesy in CONFIRMATION_COURTESIES:
        if phrase.endswith(courtesy):
            phrase = phrase[:-len(courtesy)]
            break
    lead, separator, remainder = phrase.partition(" ")
    if phrase in AFFIRMATIONS or (separator and lead in AFFIRMATIVE_LEAD_INS and remainder in AFFIRMATIONS):
        return "confirmed"
    if phrase in DECLINES:
        return "declined"
    return None


@dataclass(frozen=True)
class BookingReadback:
    version: int
    text: str
    request: ReservationRequest | None = None
    attempt_id: str = field(default_factory=lambda: uuid4().hex)


class BookingConfirmation:
    def __init__(self) -> None:
        self.pending: BookingReadback | None = None
        self.confirmed_version: int | None = None

    def offer(
        self, draft: BookingDraft, version: int, request: ReservationRequest | None = None, prefix: str = "",
    ) -> BookingReadback | None:
        if self.confirmed_version == version or (self.pending and self.pending.version == version):
            return None
        if draft.date is None or draft.time is None or draft.party_size is None or draft.guest_name is None:
            return None
        guests = "guest" if draft.party_size == 1 else "guests"
        date_label = spoken_date(request.date) if request else draft.date
        summary = (
            f"{date_label} at {draft.time} for {draft.party_size} {guests}, "
            f"under {draft.guest_name}"
        )
        separator = " " if summary.endswith(".") else ". "
        self.pending = BookingReadback(version, f"{prefix}{summary}{separator}Is that correct? Please say yes or no.", request)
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
