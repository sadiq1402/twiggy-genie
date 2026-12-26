import asyncio
import functools
from collections import defaultdict
from contextvars import ContextVar

# one server instance, so an in-process lock per user serialises cart reads and writes
_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_held: ContextVar[str | None] = ContextVar("held_user_lock", default=None)


def per_user(fn):
    @functools.wraps(fn)
    async def wrapper(s, user, *args, **kwargs):
        if _held.get() == user.id:
            return await fn(s, user, *args, **kwargs)
        async with _locks[user.id]:
            token = _held.set(user.id)
            try:
                return await fn(s, user, *args, **kwargs)
            finally:
                _held.reset(token)

    return wrapper
