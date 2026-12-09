import os
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from dotenv import dotenv_values

BOOKING_WINDOW_DAYS = 14
DAILY_RESERVATIONS = 5
DAILY_GUESTS = 20
AvailabilityStatus = Literal["available", "unavailable", "outside_window", "invalid_party"]


@dataclass(frozen=True)
class Availability:
    status: AvailabilityStatus
    alternative: date | None = None


@dataclass(frozen=True)
class ReservationRequest:
    date: date
    time: str
    party_size: int
    guest_name: str


@dataclass(frozen=True)
class Reservation:
    id: str
    request: ReservationRequest


@dataclass(frozen=True)
class DayCapacity:
    date: date
    reservations: int
    guests: int


class ReservationServiceError(Exception):
    """The service could not determine the outcome of an operation."""


class MockReservationService:
    def __init__(self, today: Callable[[], date]) -> None:
        self.today = today
        self._lock = Lock()
        self._reservations: dict[date, list[Reservation]] = defaultdict(list)
        self._attempts: dict[str, Reservation | Availability] = {}

    def inventory(self) -> list[DayCapacity]:
        with self._lock:
            return self._inventory(self.today())

    def reset(self) -> list[DayCapacity]:
        with self._lock:
            today = self.today()
            for offset in range(BOOKING_WINDOW_DAYS + 1):
                self._reservations.pop(today + timedelta(days=offset), None)
            # Keep attempt outcomes as receipts. A retry must never recreate a cleared booking.
            return self._inventory(today)

    def is_active(self, day: date, reservation_id: str) -> bool:
        with self._lock:
            return any(item.id == reservation_id for item in self._reservations.get(day, ()))

    def _inventory(self, today: date) -> list[DayCapacity]:
        days = []
        for offset in range(BOOKING_WINDOW_DAYS + 1):
            day = today + timedelta(days=offset)
            reservations = self._reservations.get(day, ())
            days.append(DayCapacity(
                day, DAILY_RESERVATIONS - len(reservations),
                DAILY_GUESTS - sum(reservation.request.party_size for reservation in reservations),
            ))
        return days

    def check(self, requested_date: date, party_size: int) -> Availability:
        with self._lock:
            return self._check(requested_date, party_size)

    def book(self, attempt_id: str, request: ReservationRequest) -> Reservation | Availability:
        with self._lock:
            existing = self._attempts.get(attempt_id)
            if existing is not None:
                return existing
            availability = self._check(request.date, request.party_size)
            result: Reservation | Availability = availability
            if availability.status == "available":
                result = Reservation(uuid4().hex, request)
                self._reservations[request.date].append(result)
            self._attempts[attempt_id] = result
            return result

    def _check(self, requested_date: date, party_size: int) -> Availability:
        today = self.today()
        last_date = today + timedelta(days=BOOKING_WINDOW_DAYS)
        if not today <= requested_date <= last_date:
            return Availability("outside_window")
        if not 1 <= party_size <= DAILY_GUESTS:
            return Availability("invalid_party")
        if self._fits(requested_date, party_size):
            return Availability("available")
        for offset in range(1, (last_date - requested_date).days + 1):
            alternative = requested_date + timedelta(days=offset)
            if self._fits(alternative, party_size):
                return Availability("unavailable", alternative)
        return Availability("unavailable")

    def _fits(self, day: date, party_size: int) -> bool:
        reservations = self._reservations.get(day, ())
        return (
            len(reservations) < DAILY_RESERVATIONS
            and sum(reservation.request.party_size for reservation in reservations) + party_size <= DAILY_GUESTS
        )


def configured_reservation_service() -> MockReservationService:
    config = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
    timezone = ZoneInfo(os.getenv("RESTAURANT_TIMEZONE") or config.get("RESTAURANT_TIMEZONE") or "Asia/Kolkata")
    return MockReservationService(lambda: datetime.now(timezone).date())
