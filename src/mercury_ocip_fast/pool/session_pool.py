import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine
from contextlib import asynccontextmanager, suppress
from typing import Any

import attrs

from mercury_ocip_fast.exceptions import (
    MErrorPoolClosed,
    MErrorPoolExhausted,
)
from mercury_ocip_fast.session.session import SessionAtom

logger = logging.getLogger(__name__)


@attrs.define(slots=True, frozen=True)
class SessionPoolSettings:
    """Config for the Session Pool."""

    max_size: int = 5
    acquire_timeout: float = 10.0
    wait_timeout: float = 10.0


@attrs.define(slots=True)
class SessionPool[A: SessionAtom[Any]]:
    """An async pool of reusable session atoms.

    Borrow a session with ``acquire`` or the ``session`` context manager,
    use it, then return it with ``release``.
    """

    default_factory: Callable[[], Awaitable[A]]
    pool_settings: SessionPoolSettings = attrs.field(default=SessionPoolSettings())
    idle: list[A] = attrs.field(factory=list)
    sessions: list[A] = attrs.field(factory=list)
    semaphore: asyncio.Semaphore = attrs.field(init=False)
    drained: asyncio.Event = attrs.field(factory=asyncio.Event)
    closing: set[asyncio.Task[None]] = attrs.field(factory=set)
    replenishing: set[asyncio.Task[None]] = attrs.field(factory=set)
    closed: bool = attrs.field(default=False)

    def __attrs_post_init__(self) -> None:
        self.semaphore = asyncio.Semaphore(self.pool_settings.max_size)
        logger.debug("Pool initialized (max_size=%d)", self.pool_settings.max_size)

    @property
    def in_use(self) -> int:
        """Count of sessions currently checked out."""
        return len(self.sessions) - len(self.idle)

    def spawn(
        self, coro: Coroutine[Any, Any, None], bucket: set[asyncio.Task[None]]
    ) -> None:
        """Schedule a background task and track it until completion."""
        task = asyncio.create_task(coro)
        bucket.add(task)
        task.add_done_callback(bucket.discard)

    async def replenish(self) -> None:
        """Open and authenticate one replacement session into the idle stack."""
        async with self.semaphore:
            if self.closed or len(self.sessions) >= self.pool_settings.max_size:
                return
            try:
                self.idle.append(await self.make())
            except Exception as e:  # noqa: BLE001
                logger.warning("Background session replenishment failed: %s", e)

    async def make(self) -> A:
        """Create and register a new session."""
        atom = await self.default_factory()

        if self.closed:
            with suppress(Exception):
                await atom.close()
            raise MErrorPoolClosed("Cannot acquire from a closed pool.")

        self.sessions.append(atom)

        logger.debug(
            "Created new session %s (total: %d)",
            getattr(atom, "session_id", "?"),
            len(self.sessions),
        )
        return atom

    def discard(self, atom: A) -> None:
        """Remove ``atom`` from bookkeeping and close it in the background."""
        with suppress(ValueError):
            self.sessions.remove(atom)

        async def close_safely() -> None:
            with suppress(Exception):
                await atom.close()

        self.spawn(close_safely(), self.closing)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[A]:
        """Borrow a session for the duration of an ``async with`` block."""
        atom = await self.acquire()
        healthy = True
        try:
            yield atom
        except BaseException:
            healthy = False
            raise
        finally:
            await self.release(atom, healthy=healthy)

    async def acquire(self) -> A:
        """Check out a session from the pool."""
        if self.closed:
            logger.warning("Acquire attempted on closed pool")
            raise MErrorPoolClosed("Cannot acquire from a closed pool.")

        try:
            await asyncio.wait_for(
                self.semaphore.acquire(),
                timeout=self.pool_settings.acquire_timeout,
            )
        except TimeoutError as e:
            logger.warning(
                "No session available within %ss",
                self.pool_settings.acquire_timeout,
            )
            raise MErrorPoolExhausted(
                f"No session available within {self.pool_settings.acquire_timeout}s"
            ) from e

        try:
            while self.idle:
                atom = self.idle.pop()
                if atom.is_alive and not atom.is_stale:
                    logger.debug(
                        "Reusing idle session %s (idle: %d)",
                        getattr(atom, "session_id", "?"),
                        len(self.idle),
                    )
                    return atom

                logger.debug(
                    "Discarding unhealthy idle session %s",
                    getattr(atom, "session_id", "?"),
                )
                self.discard(atom)

            return await self.make()
        except BaseException:
            self.semaphore.release()
            raise

    async def release(self, atom: A, healthy: bool = True) -> None:
        """Return a session to the pool, or rotate/discard it."""
        try:
            if not healthy or not atom.is_alive or self.closed:
                reason = "closed" if self.closed else "unhealthy"
                logger.debug(
                    "Discarding session %s on return (%s)",
                    getattr(atom, "session_id", "?"),
                    reason,
                )
                self.discard(atom)
            elif atom.needs_refresh:
                logger.debug(
                    "Rotating aging session %s in background",
                    getattr(atom, "session_id", "?"),
                )
                self.discard(atom)
                self.spawn(self.replenish(), self.replenishing)
            else:
                self.idle.append(atom)
                logger.debug(
                    "Returned session %s to pool (idle: %d)",
                    getattr(atom, "session_id", "?"),
                    len(self.idle),
                )
        finally:
            self.semaphore.release()
            if self.closed and self.in_use == 0:
                self.drained.set()

    async def close(self) -> None:
        """Shut the pool down and close every session."""
        if self.closed:
            return

        self.closed = True
        logger.info("Closing session pool...")

        for task in list(self.replenishing):
            task.cancel()

        if self.replenishing:
            await asyncio.gather(*self.replenishing, return_exceptions=True)

        while self.idle:
            self.discard(self.idle.pop())

        if self.in_use > 0:
            logger.info("Waiting for %d in-use session(s)...", self.in_use)
            try:
                await asyncio.wait_for(
                    self.drained.wait(),
                    timeout=self.pool_settings.wait_timeout,
                )
            except TimeoutError:
                logger.warning(
                    "Timeout: %d session(s) still in use after %ss. Force closing...",
                    self.in_use,
                    self.pool_settings.wait_timeout,
                )
                for atom in list(self.sessions):
                    self.discard(atom)

        if self.closing:
            await asyncio.gather(*self.closing, return_exceptions=True)

        self.sessions.clear()
        logger.info("Session pool closed")
