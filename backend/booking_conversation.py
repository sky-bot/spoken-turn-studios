from collections import deque
from datetime import UTC, date, datetime
from time import perf_counter

from booking_confirmation import BookingConfirmation, BookingReadback, ConfirmationDecision
from booking_dates import resolve_booking_date, spoken_date
from booking_draft import BookingDraftSession, BookingField, BookingUpdate, RequestedFields
from reservations import (
    DAILY_GUESTS, Availability, MockReservationService, Reservation, ReservationRequest, ReservationServiceError,
)

MISSING_PROMPTS: dict[BookingField, str] = {
    "date": "What date would you like?",
    "time": "What time would you like? Please include A.M. or P.M.",
    "party_size": "How many guests will be in your party?",
    "guest_name": "What name should I put on the booking?",
}
DETAIL_LABELS: dict[BookingField, str] = {
    "date": "the date",
    "time": "the time including A.M. or P.M.",
    "party_size": "the number of guests",
    "guest_name": "the name for the booking",
}


class BookingConversation:
    def __init__(self, reservations: MockReservationService) -> None:
        self.reservations = reservations
        self.draft = BookingDraftSession()
        self.confirmation = BookingConfirmation()
        self.requested_field: RequestedFields | None = None
        self.last_attempt: str | None = None
        self.last_reservation: Reservation | None = None
        self.last_booking_write_ms: float | None = None
        self.trace: deque[dict] = deque(maxlen=40)

    def record(self, event: str, **details) -> None:
        if self.last_attempt is not None:
            self.trace.append({
                "event": event, "at": datetime.now(UTC).isoformat(),
                "attempt_id": self.last_attempt, **details,
            })

    def snapshot(self, turn_id: str) -> dict:
        fields = self.draft.draft.model_dump()
        return {
            "type": "booking_draft", "turn_id": turn_id, "draft": fields,
            "missing_fields": [field for field, value in fields.items() if value is None],
            "draft_version": self.draft.version,
        }

    def clear_if_reset(self) -> bool:
        reservation = self.last_reservation
        if reservation is None or self.reservations.is_active(reservation.request.date, reservation.id):
            return False
        # Keep the version monotonic so an old consent cannot authorize the next draft.
        self.draft.propose_date(None)
        self.confirmation = BookingConfirmation()
        self.last_reservation = None
        self.record("inventory_reset", reservation_id=reservation.id)
        return True

    def respond(
        self,
        turn_id: str,
        transcript: str,
        decision: ConfirmationDecision | None,
        update: BookingUpdate | None,
        readback_at_start: BookingReadback | None,
    ) -> list[dict]:
        self.last_booking_write_ms = None
        awaiting_current_confirmation = (
            readback_at_start is not None and readback_at_start is self.confirmation.pending
            and readback_at_start.version == self.draft.version
        )

        def retry_confirmation() -> list[dict]:
            return [
                self.snapshot(turn_id),
                {**self._response(turn_id, "Please say yes to book, or no to change the details."),
                 "type": "booking_retry"},
            ]

        if decision is None and update is None:
            self.confirmation.pending = None
            return [
                {"type": "booking_draft_error", "turn_id": turn_id, "code": "booking_extraction_failed"},
                self._response(turn_id, "I couldn't update the reservation details. Could you repeat that?"),
            ]

        consent = None
        try:
            if decision is None and update is not None:
                previous_version = self.draft.version
                self.draft.apply(update, transcript)
                if awaiting_current_confirmation and previous_version == self.draft.version:
                    return retry_confirmation()
                self.confirmation.pending = None
                if previous_version != self.draft.version:
                    self.last_reservation = None
                response = self._offer(turn_id)
            elif decision is not None and self.confirmation.answer(readback_at_start, self.draft.version, decision):
                consent = {
                    "type": "booking_confirmation", "turn_id": turn_id,
                    "draft_version": self.draft.version, "status": decision,
                }
                if decision == "declined":
                    response = {**consent, "text": "What booking detail would you like to change?"}
                    consent = None
                else:
                    assert readback_at_start is not None and readback_at_start.request is not None
                    response = self._book(turn_id, readback_at_start)
            else:
                # An answer recorded before a read-back arrived cannot authorize it.
                response = None
        except (ReservationServiceError, TimeoutError):
            response = self._response(turn_id, "I couldn't verify the reservation with the booking service.", "unconfirmed")

        events = [self.snapshot(turn_id)]
        if consent is not None:
            events.append(consent)
        if response is not None:
            events.append(response)
        return events

    def _response(self, turn_id: str, text: str, status: str = "prompt", **details: str) -> dict:
        return {
            "type": "booking_response", "turn_id": turn_id, "draft_version": self.draft.version,
            "status": status, "text": text, **details,
        }

    def _question(
        self, turn_id: str, required: BookingField | None = None, prefix: str = "",
    ) -> dict:
        draft = self.draft.draft
        fields = [field for field in MISSING_PROMPTS if field == required or getattr(draft, field) is None]
        if len(fields) == 1:
            field, = fields
            text = MISSING_PROMPTS[field]
            details = {"field": field}
        else:
            labels = [DETAIL_LABELS[field] for field in fields]
            separator = ", and " if len(labels) > 2 else " and "
            text = f"Could you tell me {', '.join(labels[:-1])}{separator}{labels[-1]}?"
            details = {"fields": fields}
        return {
            "type": "booking_question", "turn_id": turn_id, "draft_version": self.draft.version,
            "text": prefix + text, **details,
        }

    def _offer(self, turn_id: str) -> dict | None:
        draft = self.draft.draft
        if draft.date is None:
            return self._question(turn_id)
        requested_date = resolve_booking_date(draft.date, self.reservations.today())
        if requested_date is None:
            return self._question(turn_id, "date", "I couldn't tell which date you meant. ")
        if draft.party_size is None:
            return self._question(turn_id)
        availability = self.reservations.check(requested_date, draft.party_size)
        if availability.status != "available":
            return self._handle_unavailable(turn_id, requested_date, availability)
        return self._readback_or_prompt(turn_id, requested_date)

    def _readback_or_prompt(self, turn_id: str, requested_date: date, prefix: str = "") -> dict | None:
        draft = self.draft.draft
        if draft.time is None or draft.guest_name is None:
            return self._question(turn_id, prefix=prefix)
        assert draft.party_size is not None
        request = ReservationRequest(requested_date, draft.time, draft.party_size, draft.guest_name)
        readback = self.confirmation.offer(draft, self.draft.version, request, prefix)
        if readback is None:
            return None
        return {
            "type": "booking_readback", "turn_id": turn_id,
            "draft_version": readback.version, "text": readback.text,
        }

    def _handle_unavailable(self, turn_id: str, requested_date: date, availability: Availability) -> dict | None:
        if availability.status == "outside_window":
            return self._question(turn_id, "date", "I can book from today through 14 days from today. ")
        if availability.status == "invalid_party":
            return self._question(turn_id, "party_size", f"I can accommodate up to {DAILY_GUESTS} guests. ")
        prefix = f"I don't have room for your party on {spoken_date(requested_date)}. "
        if availability.alternative is None:
            return self._question(turn_id, "date", prefix + "There's no later date with room for your party in the booking window. ")
        self.draft.propose_date(availability.alternative.isoformat())
        if self.draft.draft.time is None or self.draft.draft.guest_name is None:
            prefix += f"I can offer {spoken_date(availability.alternative)}. "
            return self._readback_or_prompt(turn_id, availability.alternative, prefix)
        return self._readback_or_prompt(turn_id, availability.alternative, prefix + "I can offer ")

    def _book(self, turn_id: str, readback: BookingReadback) -> dict | None:
        assert readback.request is not None
        self.last_attempt = readback.attempt_id
        self.record("draft_confirmed", draft_version=readback.version, date=readback.request.date.isoformat(),
                    party_size=readback.request.party_size)
        self.record("booking_attempt")
        write_started = perf_counter()
        try:
            reservation = self.reservations.book(readback.attempt_id, readback.request)
        except (ReservationServiceError, TimeoutError):
            self.record("outcome_unknown")
            raise
        finally:
            self.last_booking_write_ms = (perf_counter() - write_started) * 1000
        if not isinstance(reservation, Reservation):
            self.record("booking_rejected", status=reservation.status)
            return self._handle_unavailable(turn_id, readback.request.date, reservation)
        self.last_reservation = reservation
        self.record("reservation_committed", reservation_id=reservation.id)
        details = reservation.request
        guests = "guest" if details.party_size == 1 else "guests"
        text = (
            f"You're booked for {spoken_date(details.date)} at {details.time} "
            f"for {details.party_size} {guests}, under {details.guest_name}"
        )
        return self._response(
            turn_id, text.rstrip(".") + ". Thank you for booking with us.", "booked",
            reservation_id=reservation.id, attempt_id=readback.attempt_id,
        )
