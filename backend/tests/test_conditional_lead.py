import asyncio
from unittest.mock import AsyncMock

import pytest

from main import wait_for_booking


def test_fast_success_and_failure_skip_lead():
    async def check():
        acknowledge = AsyncMock()
        ready = asyncio.create_task(asyncio.sleep(0, result="draft"))
        assert await wait_for_booking(ready, acknowledge) == "draft"

        async def fail():
            raise ValueError("invalid")

        with pytest.raises(ValueError):
            await wait_for_booking(asyncio.create_task(fail()), acknowledge)
        acknowledge.assert_not_awaited()

    asyncio.run(check())


def test_slow_request_acknowledged_once_without_restarting():
    async def check():
        gate = asyncio.Event()
        extraction = asyncio.create_task(gate.wait())
        acknowledge = AsyncMock(side_effect=lambda task: gate.set())
        assert await wait_for_booking(extraction, acknowledge, delay=0)
        acknowledge.assert_awaited_once_with(extraction)

    asyncio.run(check())


def test_disconnect_cancels_pending_extraction_and_lead():
    async def check():
        acknowledge = AsyncMock()
        extraction = asyncio.create_task(asyncio.Event().wait())
        waiter = asyncio.create_task(wait_for_booking(extraction, acknowledge))
        await asyncio.sleep(0)
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert extraction.cancelled()
        acknowledge.assert_not_awaited()

    asyncio.run(check())
