import asyncio
from unittest.mock import AsyncMock

from booking_draft import BookingExtractionError
from provisional import Provisional, party_correction


def test_revisions_never_publish_stale_updates():
    async def check():
        extractor = AsyncMock()
        timing = {}
        proposal = Provisional(extractor, None, timing)
        proposal.revise("Four under Priya", True)
        await asyncio.sleep(0.25)
        proposal.revise("Six under Priya", True)
        assert await proposal.resolve("Six under Priya") is None
        assert extractor.extract.await_count == 1

    asyncio.run(check())


def test_matching_final_reuses_success_only():
    async def check():
        extractor = AsyncMock()
        extractor.extract.side_effect = ["draft", BookingExtractionError()]
        for expected in ("draft", None):
            proposal = Provisional(extractor, None, {})
            proposal.revise("Four under Priya", True)
            await asyncio.sleep(0.25)
            assert await proposal.resolve("Four under Priya.") == expected

    asyncio.run(check())


def test_party_correction_is_narrow():
    assert party_correction("Actually, make that six.").party_size == 6
    for phrase in ("make that six PM", "make that six or seven", "yes", "make that zero"):
        assert party_correction(phrase) is None


def test_punctuation_revision_reuses_one_request():
    async def check():
        extractor = AsyncMock()
        extractor.extract.return_value = "draft"
        proposal = Provisional(extractor, None, {})
        proposal.revise("Tomorrow at seven for four under Priya", True)
        await asyncio.sleep(0.25)
        proposal.revise("Tomorrow, at seven, for four, under Priya.", True)
        assert await proposal.resolve("Tomorrow at seven for four under Priya!") == "draft"
        assert extractor.extract.await_count == 1
    asyncio.run(check())


def test_content_changes_require_fresh_extraction():
    from provisional import normalized
    original = "Tomorrow at 7.30 for four under Priya"
    for revised in (
        "Tomorrow at 7.30 for six under Priya",
        "Friday at 7.30 for four under Priya",
        "Tomorrow at 7.30 for four under Riya",
        "Tomorrow at 7 30 for four under Priya",
        "Tomorrow at 7.30 for four under Priya?",
        "Tomorrow at 7.30 for four under Priya actually no",
    ):
        assert normalized(original) != normalized(revised)
