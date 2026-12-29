"""Non-blocking admission control for bounded asynchronous work."""
from __future__ import annotations

import asyncio


class RequestAdmission:
    """Limit running plus queued work without making callers wait for a slot."""

    def __init__(self, capacity: int):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self._slots = asyncio.BoundedSemaphore(capacity)

    async def try_acquire(self) -> bool:
        # There is no suspension between checking and acquiring an available
        # semaphore slot, so event-loop tasks cannot over-admit the capacity.
        if self._slots.locked():
            return False
        await self._slots.acquire()
        return True

    def release(self) -> None:
        self._slots.release()
