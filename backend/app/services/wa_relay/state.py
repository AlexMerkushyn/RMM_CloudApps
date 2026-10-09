"""Redis state of «בוט טכנאים»: one lock for the whole bot (a message of a customer and of a technician touch the same
channel, and the traffic is small — everything runs in order), the heartbeat for the dashboard."""
import secrets
import time

import redis

from app.core.config import settings

_client: redis.Redis | None = None
LOCK = "wr:lock"
LOCK_TTL = 300
STATE = "wr:state"


def r() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)
    return _client


def lock() -> str | None:
    token = secrets.token_hex(8)
    return token if r().set(LOCK, token, nx=True, ex=LOCK_TTL) else None


def unlock(token: str) -> None:
    if r().get(LOCK) == token:
        r().delete(LOCK)


def mark(**fields) -> None:
    try:
        r().hset(STATE, mapping={k: ("" if v is None else str(v)) for k, v in fields.items()})
    except redis.RedisError:
        pass


def get_state() -> dict:
    try:
        return r().hgetall(STATE) or {}
    except redis.RedisError as e:
        return {"redis_error": str(e)}


def now_ts() -> str:
    return str(int(time.time()))
