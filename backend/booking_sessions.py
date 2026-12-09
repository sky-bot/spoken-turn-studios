import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from uuid import UUID

from dotenv import dotenv_values

from booking_conversation import BookingConversation
from reservations import MockReservationService


@dataclass
class BookingCall:
    conversation: BookingConversation
    generation: int = 0
    disconnected_at: float | None = None
    last_response: dict | None = None
    drop_next_booking: bool = False

    def restore_response(self) -> dict | None:
        if self.conversation.clear_if_reset() and self.last_response and self.last_response.get("status") == "booked":
            self.last_response = None
        return self.last_response


class BookingCalls:
    def __init__(self, clock: Callable[[], float] = monotonic, ttl: float = 30 * 60) -> None:
        self._clock = clock
        self._ttl = ttl
        self._calls: dict[tuple[str, UUID], BookingCall] = {}

    def attach(self, owner: str, call_id: UUID | None, reservations: MockReservationService) -> tuple[BookingCall, bool]:
        now = self._clock()
        expired = [key for key, call in self._calls.items()
                   if call.disconnected_at is not None and now - call.disconnected_at >= self._ttl]
        for key in expired:
            del self._calls[key]
        key = (owner, call_id) if call_id is not None else None
        call = self._calls.get(key) if key is not None else None
        resumed = call is not None
        if call is None:
            call = BookingCall(BookingConversation(reservations))
            if key is not None:
                self._calls[key] = call
        elif call.disconnected_at is None:
            call.conversation.record("disconnected")
        call.generation += 1
        call.disconnected_at = None
        return call, resumed

    def detach(self, call: BookingCall, generation: int) -> None:
        if generation == call.generation:
            call.disconnected_at = self._clock()
            call.conversation.record("disconnected")


def configured_demo_disconnect() -> bool:
    config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
    return os.getenv("BOOKING_DEMO_DISCONNECT", config.get("BOOKING_DEMO_DISCONNECT") or "") == "1"
