"""Redis state of the WhatsApp bot: a lock per phone (messages in order), the tick heartbeat for the dashboard."""
import secrets
import time

import redis

from app.core.config import settings

_client: redis.Redis | None = None
LOCK_TTL = 180
STATE = "wa:state"


def r() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=5)
    return _client


def lock_phone(phone: str) -> str | None:
    token = secrets.token_hex(8)
    return token if r().set(f"wa:lock:{phone}", token, nx=True, ex=LOCK_TTL) else None


def unlock_phone(phone: str, token: str) -> None:
    key = f"wa:lock:{phone}"
    if r().get(key) == token:
        r().delete(key)


def lock_tick() -> bool:
    return bool(r().set("wa:tick", "1", nx=True, ex=30))


def unlock_tick() -> None:
    r().delete("wa:tick")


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
