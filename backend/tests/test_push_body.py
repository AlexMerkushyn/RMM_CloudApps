"""Public push endpoints read the body only after the token is proven (security audit 2026-11-06, 2-L3)."""
import asyncio

import pytest

from app.utils import push_body


class FakeRequest:
    def __init__(self, chunks, headers=None):
        self.chunks, self.headers, self.consumed = chunks, headers or {}, 0

    async def stream(self):
        for c in self.chunks:
            self.consumed += 1
            yield c


def run(coro):
    return asyncio.run(coro)


def test_bad_token_stops_before_the_rest_of_the_body():
    req = FakeRequest([b"cloudapps-token: bad\n"] + [b"x" * 65536] * 100)

    async def check(head):
        raise PermissionError("invalid token")
    with pytest.raises(PermissionError):
        run(push_body.read_body(req, 20 * 1024 * 1024, check, head_ends_at_newline=True))
    assert req.consumed == 1                       # only the first chunk was read


def test_good_token_reads_everything_and_limit_applies():
    seen = []

    async def check(head):
        seen.append(head)
    req = FakeRequest([b"cloudapps-token: ok\n", b"body"])
    assert run(push_body.read_body(req, 1000, check, head_ends_at_newline=True)) == b"cloudapps-token: ok\nbody"
    assert seen == [b"cloudapps-token: ok\n"]
    with pytest.raises(push_body.BodyTooLarge):
        run(push_body.read_body(FakeRequest([b"x" * 600, b"x" * 600]), 1000))
    with pytest.raises(push_body.BodyTooLarge):
        run(push_body.read_body(FakeRequest([], {"content-length": "5000"}), 1000))


def test_short_body_is_still_checked():
    seen = []

    async def check(head):
        seen.append(head)
    assert run(push_body.read_body(FakeRequest([b"{}"]), 1000, check)) == b"{}"
    assert seen == [b"{}"]


def test_ip_limit_counts_and_fails_open(monkeypatch):
    class R:
        n = 0
        def incr(self, k): R.n += 1; return R.n
        def expire(self, k, s): pass
    monkeypatch.setattr("redis.from_url", lambda *a, **k: R())
    assert [push_body.ip_over_limit("1.2.3.4", "t", 2) for _ in range(3)] == [False, False, True]
    assert push_body.ip_over_limit("1.2.3.4", "t", 0) is False
    monkeypatch.setattr("redis.from_url", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))
    assert push_body.ip_over_limit("1.2.3.4", "t", 1) is False
