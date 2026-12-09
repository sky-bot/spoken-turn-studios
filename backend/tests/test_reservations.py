from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from uuid import uuid4

import pytest

from booking_dates import resolve_booking_date
from booking_conversation import BookingConversation
from booking_draft import BookingUpdate
from booking_sessions import BookingCalls
from reservations import Availability, MockReservationService, Reservation, ReservationRequest


TODAY = date(2026, 12, 7)


def request(day, party_size):
    return ReservationRequest(day, "7 PM", party_size, "Priya")


@pytest.mark.parametrize(("offset", "expected"), [(-1, "outside_window"), (0, "available"), (14, "available"), (15, "outside_window")])
def test_window_boundaries(offset, expected):
    service = MockReservationService(lambda: TODAY)
    assert service.check(TODAY + timedelta(days=offset), 1).status == expected


def test_five_reservations_limit_applies_even_with_room_for_guests():
    service = MockReservationService(lambda: TODAY)
    for index in range(5):
        assert isinstance(service.book(str(index), request(TODAY, 1)), Reservation)
    assert service.book("sixth", request(TODAY, 1)) == Availability("unavailable", TODAY + timedelta(days=1))


def test_party_must_fit_and_alternative_skips_days_without_enough_seats():
    service = MockReservationService(lambda: TODAY)
    tomorrow = TODAY + timedelta(days=1)
    for index, size in enumerate((5, 5, 4, 4)):
        service.book(str(index), request(TODAY, size))
    service.book("tomorrow", request(tomorrow, 18))
    assert service.check(TODAY, 3) == Availability("unavailable", TODAY + timedelta(days=2))
    assert service.check(TODAY, 21).status == "invalid_party"
    assert isinstance(service.book("exact", request(TODAY, 2)), Reservation)
    assert service.check(TODAY, 1).status == "unavailable"


def test_booking_search_does_not_offer_a_date_outside_the_window():
    service = MockReservationService(lambda: TODAY)
    last_date = TODAY + timedelta(days=14)
    service.book("full", request(last_date, 20))
    assert service.check(last_date, 1) == Availability("unavailable")


def test_concurrent_duplicate_attempts_charge_capacity_once():
    service = MockReservationService(lambda: TODAY)
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: service.book("same", request(TODAY, 4)), range(10)))
    assert all(result is results[0] for result in results)
    assert isinstance(results[0], Reservation)
    assert service.check(TODAY, 16).status == "available"
    assert service.check(TODAY, 17).status == "unavailable"
    for index in range(4):
        assert isinstance(service.book(str(index), request(TODAY, 1)), Reservation)
    assert service.check(TODAY, 1).status == "unavailable"


def test_concurrent_distinct_attempts_cannot_both_claim_the_last_capacity():
    service = MockReservationService(lambda: TODAY)
    service.book("existing", request(TODAY, 18))
    assert service.check(TODAY, 2).status == "available"
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda key: service.book(key, request(TODAY, 2)), ["a", "b"]))
    assert sum(isinstance(result, Reservation) for result in results) == 1
    assert Availability("unavailable", TODAY + timedelta(days=1)) in results
    for key, result in zip(("a", "b"), results, strict=True):
        assert service.book(key, request(TODAY, 2)) is result


def test_reset_preserves_past_reservations_and_does_not_recreate_cleared_attempts():
    today = TODAY
    service = MockReservationService(lambda: today)
    past = service.book("past", request(TODAY, 2))
    today += timedelta(days=1)
    current = service.book("current", request(today, 4))
    assert isinstance(past, Reservation)
    assert isinstance(current, Reservation)
    assert all((day.reservations, day.guests) == (5, 20) for day in service.reset())
    assert service.is_active(TODAY, past.id)
    assert service.book("current", request(today, 4)) == current
    assert not service.is_active(today, current.id)
    assert service.check(today, 20).status == "available"


def test_booking_session_is_scoped_to_sign_in_and_expires_after_disconnect():
    clock = 0.0
    calls = BookingCalls(clock=lambda: clock, ttl=10)
    service = MockReservationService(lambda: TODAY)
    call_id = uuid4()
    original, resumed = calls.attach("owner-a", call_id, service)
    assert not resumed
    calls.detach(original, original.generation)
    other, resumed = calls.attach("owner-b", call_id, service)
    assert not resumed and other is not original
    clock = 9
    restored, resumed = calls.attach("owner-a", call_id, service)
    assert resumed and restored is original
    calls.detach(restored, restored.generation)
    clock = 19
    fresh, resumed = calls.attach("owner-a", call_id, service)
    assert not resumed and fresh is not original


def test_declining_the_readback_does_not_consume_capacity():
    service = MockReservationService(lambda: TODAY)
    conversation = BookingConversation(service)
    update = BookingUpdate(date="today", time="7 PM", party_size=4, guest_name="Priya", unclear_fields=[])
    conversation.respond("request", "Today at 7 PM for four under Priya.", None, update, None)
    readback = conversation.confirmation.pending
    assert readback is not None
    events = conversation.respond("no", "No.", "declined", None, readback)
    assert events[-1]["status"] == "declined"
    assert service.check(TODAY, 20).status == "available"


def test_relative_date_is_bound_to_the_readback_across_midnight():
    today = TODAY
    service = MockReservationService(lambda: today)
    conversation = BookingConversation(service)
    update = BookingUpdate(date="tomorrow", time="7 PM", party_size=4, guest_name="Priya", unclear_fields=[])
    conversation.respond("request", "Tomorrow at 7 PM for four under Priya.", None, update, None)
    readback = conversation.confirmation.pending
    assert readback is not None
    today += timedelta(days=1)
    events = conversation.respond("yes", "Yes.", "confirmed", None, readback)
    assert events[-1]["status"] == "booked"
    assert "December 8" in events[-1]["text"]
    assert service.check(today, 20).status == "unavailable"
    assert service.check(today + timedelta(days=1), 20).status == "available"


@pytest.mark.parametrize(("phrase", "expected"), [
    ("today", TODAY), ("tomorrow", TODAY + timedelta(days=1)), ("Friday", date(2026, 12, 11)),
    ("next Friday", date(2026, 12, 18)), ("2026-12-20", date(2026, 12, 20)),
    ("Friday, December 11th, 2026", date(2026, 12, 11)), ("11th of December", date(2026, 12, 11)),
    ("December 99", None), ("Saturday, December 11", None), ("later this month", None),
])
def test_spoken_dates(phrase, expected):
    assert resolve_booking_date(phrase, TODAY) == expected
