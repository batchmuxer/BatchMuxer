"""In-process change notifications for the single local service worker."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable

from starlette.concurrency import run_in_threadpool


class QueueEvents:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.changed = asyncio.Event()
        self.closed = False

    def notify(self) -> None:
        self.loop.call_soon_threadsafe(self._wake)

    def _wake(self) -> None:
        self.changed.set()
        self.changed = asyncio.Event()

    def close(self) -> None:
        self.closed = True
        self.changed.set()

    async def stream(self, snapshot: Callable[[], str]) -> AsyncIterator[str]:
        previous = None
        while not self.closed:
            event = self.changed
            current = await run_in_threadpool(snapshot)
            if self.closed:
                return
            if current != previous:
                previous = current
                yield f"data: {current}\n\n"
            try:
                await asyncio.wait_for(event.wait(), timeout=20)
            except TimeoutError:
                yield ": keepalive\n\n"
