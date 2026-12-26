import hashlib
import secrets
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.db import Token, User

_hasher = PasswordHasher()
# verified against when the email is unknown, so both failures take the same time
DUMMY_HASH = _hasher.hash("no such user")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError:
        return False


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


async def issue_token(
    s: AsyncSession, user_id: str, kind: str, ttl: float | None = None, label: str = ""
) -> str:
    raw = f"twg_{secrets.token_urlsafe(32)}"
    expires_at = time.time() + ttl if ttl else None
    s.add(Token(hash=token_hash(raw), user_id=user_id, kind=kind, label=label, expires_at=expires_at))
    await s.commit()
    return raw


async def read_token(s: AsyncSession, raw: str) -> tuple[Token, User] | None:
    token = await s.get(Token, token_hash(raw))
    if not token or (token.expires_at and token.expires_at < time.time()):
        return None
    return token, await s.get(User, token.user_id)


class RateLimit:
    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: defaultdict[str, deque] = defaultdict(deque)

    def allowed(self, key: str) -> bool:
        hits = self._hits[key]
        while hits and hits[0] < time.monotonic() - self.window:
            hits.popleft()
        return len(hits) < self.limit

    def record(self, key: str) -> None:
        self._hits[key].append(time.monotonic())
