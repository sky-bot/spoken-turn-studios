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
        await asyncio.sleep(0.15)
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
            assert await proposal.resolve("Four under Priya.") == expected

    asyncio.run(check())


def test_party_correction_is_narrow():
    assert party_correction("Actually, make that six.").party_size == 6
    for phrase in ("make that six PM", "make that six or seven", "yes", "make that zero"):
        assert party_correction(phrase) is None

def test_readiness_callback_preserves_matching_extraction_result():
    async def check():
        extractor = AsyncMock()
        result = object()
        extractor.extract.return_value = result
        proposal = Provisional(extractor, None, {})
        seen = []
        proposal.on_ready = lambda text, update: seen.append((text, update))
        proposal.revise("Four under Priya", True)
        assert await proposal.resolve("Four under Priya.") is result
        assert seen == [("Four under Priya", result)]
    asyncio.run(check())
