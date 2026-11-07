"""The domain monitor connects to hosts that come from outside (the customer's own domains, their MX and redirect targets).
Only public addresses are allowed — never the portal's own network, loopback, link-local (cloud metadata) or private ranges
(security audit 2026-11-06, M2). A name that resolves to even one non-public address is refused. Names are checked just
before the connection; a DNS answer that changes between the check and the connection (rebinding) is not covered."""
import asyncio
import ipaddress
import socket


class BlockedAddress(OSError):
    pass


def ensure_public_sync(host: str) -> None:
    host = (host or "").strip().strip("[]").rstrip(".")
    if not host:
        raise BlockedAddress("empty host")
    try:
        addrs = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addrs = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
        except socket.gaierror as e:
            raise OSError(f"DNS: {e}") from e
    for a in addrs:
        if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
            a = a.ipv4_mapped
        if not a.is_global:
            raise BlockedAddress(f"address {a} is not public — not checked")


async def ensure_public(host: str) -> None:
    await asyncio.to_thread(ensure_public_sync, host)
