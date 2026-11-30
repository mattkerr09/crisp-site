"""One UTC clock for sale copy and offline checks."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

_instant = ContextVar("sale_instant", default=None)


def parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def now() -> datetime:
    return _instant.get() or datetime.now(timezone.utc)


@contextmanager
def at(instant: datetime):
    token = _instant.set(instant)
    try:
        yield
    finally:
        _instant.reset(token)
