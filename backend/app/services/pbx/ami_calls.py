"""Builds PBX calls out of AMI events (docs/asterisc/ami-fixtures/, PBX report 2026-11-09). Pure: events in, `calls.ingest` dicts out — no network, no database,
so it is tested on the REAL recorded sequences. The portal only listens (`read = call,cdr`): the picture of a call comes from the events of one Linkedid.

What the recordings showed (the rules below):
  * a call starts with `Newchannel` of the root channel (Uniqueid == Linkedid): a trunk channel (`PJSIP/Bezeq-…`, `PJSIP/Bezeq_JLM-…`) = incoming; an
    extension channel (`PJSIP/203-…`) = outgoing or internal, known only at the first `DialBegin` (to a trunk = outgoing, to an extension = internal).
    A feature code (`*271`) never dials, so it never becomes a call.
  * incoming: `DialBegin` to extensions = who rang (path: Exten 601 = group 601, 600 = secretary, Context custom-smart-return = Smart Return); `DialEnd ANSWER`
    from an extension = who answered; `DialBegin` to a TRUNK from an incoming call = the forward to Shidurit (not a missed call, and its answer is not an answer).
  * the call ends with `Hangup` of the root channel. `Cdr`, bridges, hold, device states carry nothing the portal needs.
  * `AttendedTransfer`: the consultation leg (`TransferTargetLinkedid`) is a call of its own that belongs to the main one — it is dropped, not logged twice.
  * a dialled number starting with `*` is not a phone call (a misdialled code that reached the trunk): never recorded.
A call that began before the listener connected has no root `Newchannel` here and is not invented (the portal cannot ask for the state: `CoreShowChannels` is denied).
Its END is still reported (`{"_late_end": linkedid, "ended_at": …}`): the call may have begun under the previous process (a deploy restarts the listener in the middle of a
talk) and then the database holds it as open; `calls.late_end` closes such a row and does nothing when there is none (PBX report 2026-11-12, stuck call)."""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Jerusalem")
TRUNK_RE = re.compile(r"^PJSIP/([A-Za-z][A-Za-z0-9_]*)-[0-9a-fA-F]+$")
EXT_RE = re.compile(r"^PJSIP/([0-9]{2,6})-[0-9a-fA-F]+$")
MAX_OPEN = 500                      # open calls kept at most (a lost Hangup must not grow the memory)
MAX_MERGED = 1000


def trunk_of(channel: Optional[str]) -> Optional[str]:
    m = TRUNK_RE.match(channel or "")
    return m.group(1) if m else None


def ext_of(channel: Optional[str]) -> Optional[str]:
    m = EXT_RE.match(channel or "")
    return m.group(1) if m else None


def clean_number(raw: Optional[str]) -> str:
    v = (raw or "").strip()
    return "anonymous" if v.lower() in ("", "<unknown>", "unknown", "anonymous") else v


def event_time(e: dict, now: Optional[datetime] = None) -> datetime:
    """`_rx` (a recorded event: Israel local time) when the event has it, otherwise the moment of receiving."""
    rx = e.get("_rx")
    if rx:
        return datetime.fromisoformat(rx).replace(tzinfo=TZ).astimezone(timezone.utc)
    return now or datetime.now(timezone.utc)


@dataclass
class _Call:
    linkedid: str
    started_at: datetime
    direction: Optional[str] = None             # in | out | internal; None until known
    root_ext: Optional[str] = None
    external: Optional[str] = None
    trunk: Optional[str] = None
    ext: Optional[str] = None
    rang: set = field(default_factory=set)
    answered_at: Optional[datetime] = None
    path: Optional[str] = None
    shidurit: bool = False
    shidurit_end: Optional[str] = None          # DialStatus of the Shidurit leg (an incoming call dialled out through a trunk); ANSWER wins
    busy: bool = False
    ignored: bool = False
    last: Optional[dict] = None

    def snapshot(self, state: str, ended_at: Optional[datetime] = None, disposition: Optional[str] = None) -> dict:
        d = {"linkedid": self.linkedid, "direction": self.direction, "external_number": self.external, "ext": self.ext, "rang_exts": sorted(self.rang),
             "state": state, "started_at": self.started_at, "answered_at": self.answered_at, "ended_at": ended_at, "trunk": self.trunk, "path": self.path,
             "disposition": disposition or ("shidurit" if self.shidurit else None)}
        return {k: v for k, v in d.items() if v is not None}


class Assembler:
    def __init__(self):
        self.calls: dict[str, _Call] = {}
        self.merged: list[str] = []

    def _emit(self, c: _Call, state: str = "ringing", ended_at=None, disposition=None) -> list[dict]:
        if c.direction is None or c.ignored or c.linkedid in self.merged:
            return []
        snap = c.snapshot("answered" if (state == "ringing" and c.answered_at) else state, ended_at, disposition)
        if snap == c.last:
            return []
        c.last = snap
        return [snap]

    def feed(self, e: dict, now: Optional[datetime] = None) -> list[dict]:
        """One AMI event → the `calls.ingest` dicts it caused (usually none) and `{"_drop": linkedid}` for a consultation leg."""
        kind, lid, t = e.get("Event"), e.get("Linkedid"), None
        if kind == "AttendedTransfer":
            main, target = e.get("TransfereeLinkedid") or e.get("OrigTransfererLinkedid"), e.get("TransferTargetLinkedid") or e.get("SecondTransfererLinkedid")
            if e.get("Result") == "Success" and target and target != main:
                self.merged.append(target)
                del self.merged[:-MAX_MERGED]
                self.calls.pop(target, None)
                return [{"_drop": target}]
            return []
        if kind not in ("Newchannel", "DialBegin", "DialEnd", "Hangup") or not lid:
            return []
        t = event_time(e, now)
        root = e.get("Uniqueid") == lid
        c = self.calls.get(lid)
        if kind == "Newchannel":
            if not root or c is not None:
                return []
            if len(self.calls) >= MAX_OPEN:
                self.calls.pop(next(iter(self.calls)))
            c = self.calls[lid] = _Call(linkedid=lid, started_at=t)
            chan = e.get("Channel")
            if trunk_of(chan):
                c.direction, c.trunk, c.external = "in", trunk_of(chan), clean_number(e.get("CallerIDNum"))
            elif ext_of(chan):
                c.root_ext = ext_of(chan)
            else:
                self.calls.pop(lid)
                return []
            return self._emit(c)
        if c is None:
            if kind == "Hangup" and root and lid not in self.merged:
                return [{"_late_end": lid, "ended_at": t}]
            return []
        if kind == "DialBegin":
            dest = e.get("DestChannel")
            if ext_of(dest):
                c.rang.add(ext_of(dest))
                if c.direction is None:
                    c.direction, c.ext = "internal", c.root_ext
                if c.direction == "in" and c.path is None:
                    if e.get("Context") == "custom-smart-return":
                        c.path = "smart_return"
                    elif str(e.get("Exten")) == "601":
                        c.path = "group601"
                    elif str(e.get("Exten")) == "600":
                        c.path = "secretary"
            elif trunk_of(dest):
                if c.direction is None:
                    number = clean_number(e.get("Exten"))
                    c.direction, c.ext, c.trunk, c.external = "out", c.root_ext, trunk_of(dest), number
                    c.ignored = number.startswith("*")
                elif c.direction == "in":
                    c.shidurit = True
            return self._emit(c)
        if kind == "DialEnd":
            status, dest = e.get("DialStatus"), e.get("DestChannel")
            if c.direction == "in" and c.shidurit and trunk_of(dest) and c.shidurit_end != "ANSWER":
                c.shidurit_end = status
            if status == "ANSWER" and c.answered_at is None:
                if c.direction == "in" and ext_of(dest):
                    c.answered_at, c.ext = t, ext_of(dest)
                elif c.direction == "out" and trunk_of(dest):
                    c.answered_at = t
                elif c.direction == "internal" and ext_of(dest):
                    c.answered_at = t
            elif status == "BUSY":
                c.busy = True
            return self._emit(c)
        if kind == "Hangup" and root:
            self.calls.pop(lid, None)
            if c.direction is None:
                return []
            disposition = "shidurit" if c.shidurit else "answered" if c.answered_at else "busy" if c.busy else "missed"
            if c.shidurit and not c.answered_at and c.shidurit_end not in (None, "ANSWER"):
                # Shidurit did not take it (PBX agent 2026-11-15: Bezeq answered «busy», cause 17) — nobody handled the call: a missed one
                disposition = "busy" if c.shidurit_end == "BUSY" else "missed"
            return self._emit(c, "ended", t, disposition)
        return []
