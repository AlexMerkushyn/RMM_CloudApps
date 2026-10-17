"""
A ScreenConnect session (RESTful API Manager, GetSessionsByFilter) → one sc_machines row (docs/screenconnect/README.md,
the real answer is described in DISCOVERY.md §4; masked samples: tests/fixtures/screenconnect_samples.json).

What the answer looks like on our server (26.6.6, 2026-10-17):
- times are ISO-8601 UTC with 7 fraction digits and «Z», some without «Z» (also UTC); «never» is 0001-01-01… in two
  spellings; SessionType is a number (Access = 2); GuestInfo holds the computer; ActiveConnections with ProcessType 2
  (Guest) = the agent is connected now; GuestClientVersion «0.0» = the agent never connected;
- OperatingSystemName often starts with invisible U+200F marks; BIOS placeholders («Default string», spaces,
  «System Serial Number»…) in serial / manufacturer / model.

Never stored (the owner's choice 2026-10-17 + secrets): the screenshot, notes (Notes, AddedNoteEvents — technicians keep
passwords there), the WOL token, the agent's public key, queued commands and their data, the client cookie.
"""
import re
from datetime import datetime, timezone
from typing import Any, Optional

INVISIBLE = re.compile("[​-‏‪-‮⁦-⁩﻿]")
TIME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})?$")
PLACEHOLDERS = {
    "default string", "system serial number", "system manufacturer", "system product name", "to be filled by o.e.m.",
    "to be filled by oem", "not specified", "not applicable", "none", "n/a", "na", "invalid", "oem", "o.e.m.",
    "chassis serial number", "base board serial number", "serial number", "123456789", "0123456789", "unknown", "empty",
}
SESSION_TYPES = {0: "Support", 1: "Meeting", 2: "Access"}

# never kept anywhere in the portal
DROP_SESSION = {
    "GuestPublicKey", "Notes", "AddedNoteEvents", "QueuedEvents", "QueuedEventType", "QueuedEventHost", "QueuedEventData",
    "QueuedEventConnectionID", "UnacknowledgedEvents", "PendingRequestEvents", "GuestScreenshotContent", "Events", "Connections",
}
DROP_GUEST = {"WakeToken", "ScreenshotContentHash", "ScreenshotContentType"}
DROP_CONNECTION = {"ClientMachineCookie"}
# kept as columns (the rest of the session goes to `data`)
AS_COLUMNS = {"SessionID", "Name", "CustomProperties", "CustomPropertyValues", "GuestInfo", "ActiveConnections", "LogonSessions",
              "LastAlteredVersion"}


def text(v: Any, limit: int = 255) -> Optional[str]:
    if v is None:
        return None
    s = INVISIBLE.sub("", str(v)).strip()
    return s[:limit] or None


def hw(v: Any, limit: int = 255) -> Optional[str]:
    """Serial / manufacturer / model: a BIOS placeholder is «unknown»."""
    s = text(v, limit)
    if not s or s.lower() in PLACEHOLDERS or re.fullmatch(r"[0\s.\-_x]*", s, re.I):
        return None
    return s


def when(v: Any) -> Optional[datetime]:
    if not v or not isinstance(v, str):
        return None
    m = TIME_RE.match(v.strip())
    if not m:
        return None
    y, mo, d, h, mi, s, frac, tz = m.groups()
    if int(y) <= 1:                     # 0001-01-01T00:00:00 / …0000001Z — «never»
        return None
    dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), int((frac or "0")[:6].ljust(6, "0")), tzinfo=timezone.utc)
    if tz and tz != "Z":
        from datetime import timedelta
        sign = 1 if tz[0] == "+" else -1
        dt -= sign * timedelta(hours=int(tz[1:3]), minutes=int(tz[4:6]))
    return dt


def iso(v: Any) -> Optional[str]:
    t = when(v)
    return t.isoformat() if t else None


def group_key(cp1: Any) -> str:
    """One customer is written several ways (ACME / Acme / acme, North-Star / North_star): lower case, and runs
    of spaces / «_» / «-» are one space. 265 spellings → 147 groups on our server (DISCOVERY.md §5)."""
    s = text(cp1) or ""
    return re.sub(r"[\s_\-]+", " ", s.lower()).strip()


def _int(v: Any) -> Optional[int]:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n or None


def _clean(v: Any) -> Any:
    """For `data`: strings without invisible marks, «never» times → None."""
    if isinstance(v, str):
        s = INVISIBLE.sub("", v).strip()
        if s.startswith("0001-01-01"):
            return None
        return s
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def props(s: dict) -> list[str]:
    vals = s.get("CustomPropertyValues")
    if not isinstance(vals, list):
        cp = s.get("CustomProperties") or {}
        vals = [cp.get(f"CustomProperty{i}") for i in range(1, 9)]
    vals = [text(x, 500) or "" for x in list(vals)[:8]]
    return vals + [""] * (8 - len(vals))


def machine(s: dict) -> dict:
    """Columns of sc_machines (+ `data`: every other field, cleaned) from one session of the API."""
    g = s.get("GuestInfo") or {}
    conns = [c for c in s.get("ActiveConnections") or [] if isinstance(c, dict)]
    guest = [c for c in conns if c.get("ProcessType") == 2]
    cp = props(s)
    user = text(g.get("LoggedOnUserName"))
    if user and text(g.get("LoggedOnUserDomain")):
        user = f"{text(g.get('LoggedOnUserDomain'))}\\{user}"
    logons = []
    for ls in s.get("LogonSessions") or []:
        name = text((ls or {}).get("DisplayName"))
        if name and name not in logons:
            logons.append(name)
    if not user and logons:
        user = logons[0]
    version = text(s.get("GuestClientVersion"), 32)
    last_conn = when(s.get("LastGuestConnectedEventTime"))
    if guest:
        status = "online"
    elif last_conn or (version and version != "0.0"):
        status = "offline"
    else:
        status = "never"
    os_name = text(g.get("OperatingSystemName"))
    data = {
        "session": _clean({k: v for k, v in s.items() if k not in DROP_SESSION and k not in AS_COLUMNS and not k.startswith("CustomProperty")}),
        "guest": _clean({k: v for k, v in g.items() if k not in DROP_GUEST}),
        "connections": _clean([{k: v for k, v in c.items() if k not in DROP_CONNECTION} for c in conns]),
        "logons": logons,
    }
    if isinstance(data["session"].get("SessionType"), int):
        data["session"]["SessionType"] = SESSION_TYPES.get(data["session"]["SessionType"], data["session"]["SessionType"])
    return {
        "session_id": str(s.get("SessionID") or "").lower(),
        "name": text(s.get("Name")),
        "group_raw": cp[0] or None,
        "group_key": group_key(cp[0]),
        "props": cp,
        "status": status,
        "machine_name": text(g.get("MachineName")),
        "domain": text(g.get("MachineDomain")),
        "user_name": user,
        "os_name": os_name,
        "os_version": text(g.get("OperatingSystemVersion"), 64) if text(g.get("OperatingSystemVersion"), 64) != "0.0" else None,
        "is_server": bool(os_name and "server" in os_name.lower()),
        "manufacturer": hw(g.get("MachineManufacturerName")),
        "model": hw(g.get("MachineModel")),
        "serial": hw(g.get("MachineSerialNumber")),
        "cpu": text(g.get("ProcessorName")),
        "cpu_cores": _int(g.get("ProcessorVirtualCount")),
        "ram_mb": _int(g.get("SystemMemoryTotalMegabytes")),
        "private_ip": text(g.get("PrivateNetworkAddress"), 64),
        "public_ip": text(s.get("GuestNetworkAddress"), 64) or (text(guest[0].get("NetworkAddress"), 64) if guest else None),
        "mac": text(g.get("HardwareNetworkAddress"), 64),
        "client_version": version,
        "last_connected_at": last_conn,
        "last_disconnected_at": when(s.get("LastGuestDisconnectedEventTime")),
        "online_since": when(guest[0].get("ConnectedTime")) if guest else None,
        "last_boot_at": when(g.get("LastBootTime")),
        "last_activity_at": when(g.get("LastActivityTime")),
        "last_event_at": when(s.get("LastEventTime")),
        "created_in_sc_at": when(s.get("FirstEventTime")),
        "data": data,
    }


def version_tuple(v: Optional[str]) -> tuple:
    try:
        return tuple(int(x) for x in (v or "").split("."))
    except ValueError:
        return ()
