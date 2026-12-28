"""Measure when a complete, matching read-back becomes available."""
import asyncio
from copy import deepcopy
from dataclasses import dataclass
from time import perf_counter

from booking_confirmation import BookingConfirmation, confirmation_decision
from booking_dates import resolve_booking_date
from deterministic_updates import deterministic_update
from provisional import normalized
from reservations import ReservationRequest, ReservationServiceError


@dataclass
class Candidate:
    key: str
    fields: dict
    text: str
    ready: float
    source: str


class SpeechProbe:
    def __init__(self, booking, requested_field=None, deterministic=False):
        self.draft = deepcopy(booking.draft)
        self.version = booking.draft.version
        self.reservations = booking.reservations
        self.requested_field = requested_field
        self.deterministic = deterministic
        self.key = None
        self.stable = 0
        self.candidate = None
        self.discarded = 0
        self.offered = 0
        self.pending = None
        self.closed = False
        self.revisions = 0
        self.eligible_revisions = 0

    def revise(self, text):
        if self.closed:
            return
        self.revisions += 1
        key = normalized(text)
        if key != self.key:
            self._cancel_pending()
        self.stable = self.stable + 1 if key == self.key else 1
        if key != self.key and self.candidate is not None:
            self.discarded += 1
            self.candidate = None
        self.key = key
        if self.deterministic and confirmation_decision(text) is None:
            update = deterministic_update(text, self.requested_field)
            if update is not None:
                self.eligible_revisions += 1
                if self.stable >= 2:
                    self.offer(text, update, "deterministic")
                elif self.pending is None:
                    try:
                        loop = asyncio.get_running_loop()
                    except RuntimeError:
                        return
                    self.pending = loop.call_later(.15, self.offer, text, update, "deterministic")

    def close(self):
        self.closed = True
        self._cancel_pending()

    def _cancel_pending(self):
        if self.pending is not None:
            self.pending.cancel()
            self.pending = None

    def offer(self, text, update, source="provisional"):
        if self.closed or normalized(text) != self.key or self.candidate is not None:
            return
        draft = deepcopy(self.draft)
        draft.apply(update, text)
        fields = draft.draft.model_dump()
        if any(value is None for value in fields.values()):
            return
        day = resolve_booking_date(fields["date"], self.reservations.today())
        if day is None:
            return
        try:
            if self.reservations.check(day, fields["party_size"]).status != "available":
                return
        except (ReservationServiceError, TimeoutError):
            return
        request = ReservationRequest(day, fields["time"], fields["party_size"], fields["guest_name"])
        readback = BookingConfirmation().offer(draft.draft, draft.version, request)
        if readback is not None:
            self.candidate = Candidate(self.key, fields, readback.text, perf_counter(), source)
            self.offered += 1

    def validate(self, transcript, response, previous_version, fields):
        self.close()
        candidate = self.candidate
        reason = (
            "no_complete_candidate" if candidate is None else
            "not_readback" if response is None or response["type"] != "booking_readback" else
            "revision_changed" if normalized(transcript) != candidate.key else
            "state_changed" if previous_version != self.version else
            "fields_changed" if fields != candidate.fields else
            "text_changed" if response["text"] != candidate.text else "matched"
        )
        window = (perf_counter() - candidate.ready) * 1000 if candidate else 0
        return {"matched": reason == "matched", "reason": reason,
                "overlap_ms": round(window, 3) if reason == "matched" else 0,
                "source": candidate.source if candidate else None,
                "offered": self.offered, "discarded": self.discarded,
                "revisions": self.revisions, "eligible_revisions": self.eligible_revisions}
