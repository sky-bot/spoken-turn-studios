from datetime import date
from booking_conversation import BookingConversation
from deterministic_updates import deterministic_update
from reservations import MockReservationService
from speech_probe import SpeechProbe

def prepared():
    booking = BookingConversation(MockReservationService(lambda: date(2026, 12, 7)))
    from booking_draft import BookingUpdate
    booking.draft.apply(BookingUpdate(date="Tomorrow", time="7 PM", party_size=4,
        guest_name="Priya", unclear_fields=[]), "Tomorrow at 7 PM for four under Priya")
    return booking

def test_probe_requires_stability_and_does_not_mutate_booking():
    booking = prepared()
    probe = SpeechProbe(booking, deterministic=True)
    before = booking.draft.draft.model_dump()
    probe.revise("Make that six guests.")
    assert probe.candidate is None
    probe.revise("Make that six guests.")
    assert probe.candidate.fields["party_size"] == 6
    assert booking.draft.draft.model_dump() == before
    assert booking.confirmation.pending is None
    version = booking.draft.version
    events = booking.respond("turn", "Make that six guests.", None,
        deterministic_update("Make that six guests."), None)
    response = next(e for e in events if e["type"] == "booking_readback")
    assert probe.validate("Make that six guests.", response, version,
                          booking.draft.draft.model_dump())["matched"]

def test_revision_discards_candidate_and_ambiguous_number_never_previews():
    probe = SpeechProbe(prepared(), deterministic=True)
    for _ in range(2):
        probe.revise("Make that six guests.")
    probe.revise("Make that four guests.")
    assert probe.candidate is None
    assert probe.discarded == 1
    for _ in range(2):
        probe.revise("Actually make that six.")
    assert probe.candidate is None

def test_final_validation_rejects_state_fields_and_text_mismatches():
    probe = SpeechProbe(prepared(), deterministic=True)
    for _ in range(2):
        probe.revise("Make that six guests.")
    candidate = probe.candidate
    response = {"type": "booking_readback", "text": candidate.text}
    assert probe.validate("Make that six guests.", response, probe.version + 1, candidate.fields)["reason"] == "state_changed"
    assert probe.validate("Make that six guests.", response, probe.version,
                          {**candidate.fields, "party_size": 9})["reason"] == "fields_changed"
    assert probe.validate("Make that six guests.", {**response, "text": "Different"},
                          probe.version, candidate.fields)["reason"] == "text_changed"
    assert not probe.validate("Make that four guests.", response, probe.version, candidate.fields)["matched"]

def test_single_complete_interim_can_stabilize_and_timer_is_cancelled():
    import asyncio
    async def check():
        probe = SpeechProbe(prepared(), deterministic=True)
        probe.revise("Make that six guests.")
        assert probe.candidate is None
        await asyncio.sleep(.17)
        assert probe.candidate is not None
        probe.revise("Make that four guests.")
        probe.close()
        await asyncio.sleep(.17)
        assert probe.candidate is None
    asyncio.run(check())

def test_closed_probe_ignores_late_model_completion():
    probe = SpeechProbe(prepared(), deterministic=True)
    probe.revise("Make that six guests.")
    probe.close()
    probe.offer("Make that six guests.", deterministic_update("Make that six guests."))
    assert probe.candidate is None
