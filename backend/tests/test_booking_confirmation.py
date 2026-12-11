import pytest

from booking_confirmation import BookingConfirmation, confirmation_decision
from booking_draft import BookingDraft


@pytest.mark.parametrize(
    ("text", "decision"),
    [
        ("Yes.", "confirmed"),
        ("Yes, that’s correct!", "confirmed"),
        ("No, that's not correct.", "declined"),
        ("Yes, but make it four.", None),
        ("Yes?", None),
        ("Yes, that is right.", "confirmed"),
        ("Yeah, that\u2019s right. Thank you!", "confirmed"),
        ("Yes, sounds good, thanks.", "confirmed"),
        ("Yes, that's right, but change the time to 8 PM.", None),
        ("Yes, that's right. Is that correct?", None),
    ],
)
def test_confirmation_requires_a_standalone_answer(text, decision):
    assert confirmation_decision(text) == decision


def test_decline_requires_a_fresh_readback_even_for_the_same_version():
    confirmation = BookingConfirmation()
    draft = BookingDraft(date="Friday", time="7 PM", party_size=1, guest_name="Akash")
    assert confirmation.offer(draft.model_copy(update={"time": None}), 0) is None
    first = confirmation.offer(draft, 1)
    assert first is not None
    assert "for 1 guest," in first.text
    assert confirmation.answer(first, 1, "declined")
    assert confirmation.confirmed_version is None
    second = confirmation.offer(draft, 1)
    assert second is not None
    assert not confirmation.answer(first, 1, "confirmed")
    assert confirmation.answer(second, 1, "confirmed")
    assert confirmation.confirmed_version == 1
    assert confirmation.offer(draft, 1) is None
