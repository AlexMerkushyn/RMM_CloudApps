"""Telephony stage 6, the AMI listener (services/pbx/ami_calls.py, ami.py, ami_service.py) on the REAL recorded sequences of the PBX
(tests/fixtures/pbx_ami = docs/asterisc/ami-fixtures, PBX report 2026-11-09). No PBX: a fake AMI port, a fake SSH tunnel account, the database for the end result.
Rows of this test: calls of the recorded linkedids (17942…) — removed at the end."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import asyncssh
import pytest
from sqlalchemy import delete, select

from app.db.session import AsyncSessionLocal
from app.models.pbx import PbxCall
from app.services.pbx import ami, ami_calls, ami_service, keys

FIX = Path(__file__).parent / "fixtures" / "pbx_ami"


def events(name: str) -> list[dict]:
    return [json.loads(line) for line in (FIX / name).read_text().splitlines() if line.strip()]


def final(name: str) -> dict | None:
    a = ami_calls.Assembler()
    out = [r for e in events(name) for r in a.feed(e) if "_drop" not in r]
    assert not a.calls, "every recorded call ends: nothing stays open"
    return out[-1] if out else None


def test_every_recorded_call_is_read_right():
    f = final("01-in-day-601-noanswer-to-shidurit.jsonl")
    assert (f["direction"], f["disposition"], f["path"], f["trunk"], f["rang_exts"]) == ("in", "shidurit", "group601", "Bezeq", ["203", "204"]) and "answered_at" not in f
    # Shidurit busy (PBX agent 2026-11-15, Bezeq cause 17): not «הועברה לשידורית» but a busy (= missed) call; NOANSWER / CANCEL → missed
    for status, disp in (("BUSY", "busy"), ("NOANSWER", "missed"), ("CANCEL", "missed")):
        a = ami_calls.Assembler()
        evs = [dict(e, DialStatus=status) if e.get("Event") == "DialEnd" and "Bezeq" in (e.get("DestChannel") or "") else e
               for e in events("01-in-day-601-noanswer-to-shidurit.jsonl")]
        out = [r for e in evs for r in a.feed(e) if "_drop" not in r]
        assert out[-1]["disposition"] == disp and "answered_at" not in out[-1], status
    f = final("02-in-day-601-answered.jsonl")
    assert (f["direction"], f["disposition"], f["ext"], f["state"], f["external_number"]) == ("in", "answered", "204", "ended", "+97239990000")
    assert (f["answered_at"] - f["started_at"]).total_seconds() == pytest.approx(3.1, abs=0.5) and (f["ended_at"] - f["answered_at"]).total_seconds() == pytest.approx(6.4, abs=0.6)
    assert final("03-in-day-601-answered-mobile.jsonl")["external_number"] == "+972500000001"
    for name, trunk in (("04-in-jlm-missed-caller-hangup.jsonl", "Bezeq_JLM"), ("05-in-missed-short.jsonl", "Bezeq")):
        f = final(name)
        assert (f["disposition"], f["trunk"], f["state"]) == ("missed", trunk, "ended") and "answered_at" not in f and "ext" not in f
    f = final("06-out-bezeq-answered.jsonl")
    assert (f["direction"], f["ext"], f["external_number"], f["trunk"], f["disposition"]) == ("out", "203", "+972500000001", "Bezeq", "answered")
    f = final("07-in-jlm-smart-return-pressed-1.jsonl")
    assert (f["path"], f["ext"], f["rang_exts"], f["trunk"], f["disposition"]) == ("smart_return", "203", ["203"], "Bezeq_JLM", "answered")
    f = final("08-in-blind-transfer-hashhash.jsonl")
    assert (f["direction"], f["ext"], f["disposition"], f["state"]) == ("in", "204", "answered", "ended")          # the call stays one call through ##
    assert final("09-feature-code-271-night-on.jsonl") is None and final("10-feature-code-271-night-off.jsonl") is None          # a service code is no call
    f = final("11-out-to-shidurit-with-hold.jsonl")
    assert (f["direction"], f["ext"], f["disposition"]) == ("out", "204", "answered")
    f = final("12-internal-203-to-204-call-waiting.jsonl")
    assert (f["direction"], f["ext"], f["rang_exts"], f["disposition"]) == ("internal", "203", ["204"], "answered")
    assert final("13-out-star-misdial-to-trunk.jsonl") is None                                                         # «*2203» reached the trunk: not a phone call
    f = final("14-in-jlm-smart-return-nopress-attended-transfer.jsonl")
    assert (f["direction"], f["ext"], f["trunk"], f["disposition"]) == ("in", "204", "Bezeq_JLM", "answered")
    assert final("16-out-emergency-SYNTHETIC.jsonl")["external_number"] == "100"                                      # the assembler reports it; `ingest` refuses it (below)


def test_a_call_the_listener_did_not_see_begin_and_junk_are_ignored():
    a = ami_calls.Assembler()
    late = [e for e in events("02-in-day-601-answered.jsonl") if e["Event"] != "Newchannel"]
    out = [r for e in late for r in a.feed(e)]
    assert len(out) == 1 and set(out[0]) == {"_late_end", "ended_at"} and out[0]["_late_end"] == events("02-in-day-601-answered.jsonl")[0]["Linkedid"] and not a.calls   # no root Newchannel: no call is invented, only its END is reported
    assert a.feed({"Event": "Newchannel", "Uniqueid": "1.1", "Linkedid": "1.1", "Channel": "Local/s@x;1"}) == [] and not a.calls
    assert a.feed({"Event": "Hangup"}) == [] and a.feed({}) == []
    assert ami_calls.clean_number("<unknown>") == "anonymous" and ami_calls.clean_number(" 0501234567 ") == "0501234567"


def test_a_consultation_leg_is_dropped_whatever_the_order():
    both = sorted(events("14-in-jlm-smart-return-nopress-attended-transfer.jsonl") + events("15-internal-consult-leg-of-attended-transfer.jsonl"), key=lambda e: e["_rx"])
    a, out = ami_calls.Assembler(), []
    for e in both:
        out += a.feed(e)
    drops = [(i, r["_drop"]) for i, r in enumerate(out) if "_drop" in r]
    assert len(drops) == 1
    at, target = drops[0]
    assert target == "1794225519.294" and not [r for r in out[at + 1:] if r.get("linkedid") == target]         # after the drop the leg is never written again
    assert {r["linkedid"] for r in out if "_drop" not in r} == {"1794225490.291", target} or {r["linkedid"] for r in out[at + 1:] if "_drop" not in r} == {"1794225490.291"}


def test_replay_into_the_database_and_the_emergency_call_is_never_written(app_client):
    async def flow():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like("17942%")))
            await db.commit()
        s = ami_service.Session()
        names = ["01-in-day-601-noanswer-to-shidurit", "02-in-day-601-answered", "04-in-jlm-missed-caller-hangup", "06-out-bezeq-answered", "09-feature-code-271-night-on",
                 "13-out-star-misdial-to-trunk", "16-out-emergency-SYNTHETIC"]
        both = sorted(events("14-in-jlm-smart-return-nopress-attended-transfer.jsonl") + events("15-internal-consult-leg-of-attended-transfer.jsonl"), key=lambda e: e["_rx"])
        stream = [e for n in names for e in events(n + ".jsonl")] + both
        try:
            for e in stream:
                await s.on_event(e)
            async with AsyncSessionLocal() as db:
                rows = (await db.execute(select(PbxCall).where(PbxCall.linkedid.like("17942%")).order_by(PbxCall.started_at))).scalars().all()
            by = {(r.direction, r.disposition, r.ext, r.trunk) for r in rows}
            return rows, by, s, len(stream)
        finally:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(PbxCall).where(PbxCall.linkedid.like("17942%")))
                await db.commit()
    rows, by, s, n = app_client.portal.call(flow)               # the database engine lives in the app's own loop
    assert ("in", "shidurit", None, "Bezeq") in by and ("in", "answered", "204", "Bezeq") in by and ("in", "missed", None, "Bezeq_JLM") in by and ("out", "answered", "203", "Bezeq") in by
    assert ("in", "answered", "204", "Bezeq_JLM") in by                                                    # the attended-transfer call (14)
    assert not [r for r in rows if r.direction == "internal"], "the consultation leg is not a call of its own"
    assert not [r for r in rows if r.external_number in ("100", "*2203")] and len(rows) == 5
    assert all(r.source == "ami" and r.state == "ended" and (r.duration_s is not None) == bool(r.answered_at) for r in rows)
    assert s.events == n and not s.asm.calls                                                                # every call ended: nothing stays open


def test_a_call_that_lost_its_end_to_a_restart_is_closed_and_stale_ones_too(app_client):
    """PBX report 2026-11-12 (stuck call): the listener was replaced in the middle of a talk and the end was thrown away. The end of an unknown call now closes the open row;
    a call that was never recorded is not invented; a row open for 4+ hours is closed by the periodic task, without an invented end time."""
    from datetime import timedelta
    from app.services.pbx import calls
    ev = events("02-in-day-601-answered.jsonl")
    lid = ev[0]["Linkedid"]
    first = [e for e in ev if e["Event"] != "Hangup" or e.get("Uniqueid") != lid]                                     # what the OLD process saw: everything but the end
    ended = next(e for e in ev if e["Event"] == "Hangup" and e.get("Uniqueid") == lid)

    async def flow():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.in_([lid, "stale.1", "stale.2", "fresh.1"])))
            await db.commit()
        old, new = ami_service.Session(), ami_service.Session()
        try:
            for e in first:
                await old.on_event(e)
            async with AsyncSessionLocal() as db:
                before = (await db.execute(select(PbxCall).where(PbxCall.linkedid == lid))).scalars().first()
                state_before = (before.state, before.ended_at)
            await new.on_event(ended)                                                                                 # the NEW process only sees the end
            await new.on_event({**ended, "Linkedid": "never.recorded", "Uniqueid": "never.recorded"})
            async with AsyncSessionLocal() as db:
                row = (await db.execute(select(PbxCall).where(PbxCall.linkedid == lid))).scalars().first()
                ghost = (await db.execute(select(PbxCall).where(PbxCall.linkedid == "never.recorded"))).scalars().first()
                snap = (row.state, row.ended_at is not None, row.disposition, row.duration_s, row.ext)
                await calls.late_end(db, lid, datetime.now(timezone.utc))                                                # a second end does not move the first
                again = row.ended_at
                now = datetime.now(timezone.utc)
                for linkedid, age, st in (("stale.1", 5, "answered"), ("stale.2", 6, "ringing"), ("fresh.1", 1, "answered")):
                    db.add(PbxCall(linkedid=linkedid, direction="in", state=st, started_at=now - timedelta(hours=age), answered_at=(now - timedelta(hours=age)) if st == "answered" else None,
                                   rang_exts=[], candidates=[], match="none", source="ami"))
                await db.flush()
                n = await calls.close_stale(db, now)
                got = {r.linkedid: (r.state, r.ended_at, r.duration_s, r.disposition) for r in (await db.execute(select(PbxCall).where(PbxCall.linkedid.like("%.%")))).scalars().all()
                       if r.linkedid in ("stale.1", "stale.2", "fresh.1")}
                late = await calls.late_end(db, "stale.1", now - timedelta(hours=4))                                     # the real end that arrives after the cleanup still fills the time
                await db.commit()
                return state_before, snap, ghost, again, row.ended_at, n, got, (late.ended_at is not None, late.duration_s)
        finally:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(PbxCall).where(PbxCall.linkedid.in_([lid, "stale.1", "stale.2", "fresh.1"])))
                await db.commit()
    state_before, snap, ghost, again, ended_at, n, got, late = app_client.portal.call(flow)
    assert state_before == ("answered", None)                                                                         # the stuck row of the report
    assert snap == ("ended", True, "answered", snap[3], "204") and snap[3] is not None and ghost is None and again == ended_at
    assert n == 2 and got["stale.1"] == ("ended", None, None, "answered") and got["stale.2"][0] == "ended" and got["stale.2"][3] == "missed" and got["fresh.1"][0] == "answered"
    assert late[0] is True and late[1] is not None


# ---------- the AMI protocol ----------

def frame_bytes(e: dict) -> bytes:
    lines = []
    for k, v in e.items():
        if k.startswith("_"):
            continue
        for x in (v if isinstance(v, list) else [v]):
            lines.append(f"{k}: {x}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


async def fake_ami(reader, writer, *, secret="s3cr3t", replay=(), banner=b"Asterisk Call Manager/11.0.0\r\n", hold=False):
    writer.write(banner)
    if not banner.startswith(b"Asterisk"):
        writer.close()
        return
    login = await ami.read_frame(reader)
    if login.get("Secret") != secret or login.get("Events") != "call,cdr":
        writer.write(b"Response: Error\r\nMessage: Authentication failed\r\n\r\n")
        writer.close()
        return
    writer.write(b"Response: Success\r\nMessage: Authentication accepted\r\n\r\n")
    for e in replay:
        writer.write(frame_bytes(e))
    await writer.drain()
    if hold:
        try:
            while await reader.readline():
                pass
        except Exception:
            pass
    writer.close()


def test_parse_frame_keeps_repeated_keys_as_a_list_and_login_rules():
    assert ami.parse_frame(["Event: Cdr", "did: a", "did: b", "did: c", "junk line", "Channel: PJSIP/x"]) == {"Event": "Cdr", "did": ["a", "b", "c"], "Channel": "PJSIP/x"}

    async def flow():
        async def serve(**kw):
            srv = await asyncio.start_server(lambda r, w: fake_ami(r, w, **kw), "127.0.0.1", 0)
            return srv, srv.sockets[0].getsockname()[1]
        out = {}
        srv, port = await serve()
        r, w = await asyncio.open_connection("127.0.0.1", port)
        await ami.login(r, w, "portal_ro", "s3cr3t")
        out["ok"] = True
        w.close()
        r, w = await asyncio.open_connection("127.0.0.1", port)
        with pytest.raises(ami.AmiError) as e:
            await ami.login(r, w, "portal_ro", "wrong")
        out["bad"] = (e.value.code, e.value.message)
        w.close()
        # a header can never be injected through the stored user / secret
        r, w = await asyncio.open_connection("127.0.0.1", port)
        with pytest.raises(ami.AmiError):
            await ami.login(r, w, "portal_ro", "s3cr3t\r\nAction: Originate")
        w.close()
        srv.close()
        srv2, port2 = await serve(banner=b"SSH-2.0-OpenSSH\r\n")
        r, w = await asyncio.open_connection("127.0.0.1", port2)
        with pytest.raises(ami.AmiError) as e:
            await ami.login(r, w, "portal_ro", "s3cr3t")
        out["banner"] = e.value.code
        srv2.close()
        return out
    out = asyncio.run(flow())
    assert out == {"ok": True, "bad": ("login", "Authentication failed"), "banner": "protocol"}


def test_listen_reads_a_whole_recording_and_notices_a_dead_link(monkeypatch):
    seen = []

    async def flow():
        replay = events("02-in-day-601-answered.jsonl")
        srv = await asyncio.start_server(lambda r, w: fake_ami(r, w, replay=replay), "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        await ami.login(r, w, "portal_ro", "s3cr3t")

        async def on_event(e):
            seen.append(e)
        with pytest.raises(ami.AmiError) as e:
            await ami.listen(r, w, on_event)                       # the fake closes after the replay
        assert e.value.code == "closed"
        srv.close()
        # silence: one Ping, then «no answer» = dead
        monkeypatch.setattr(ami, "PING_AFTER", 0.2)
        srv = await asyncio.start_server(lambda r, w: fake_ami(r, w, hold=True), "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        r, w = await asyncio.open_connection("127.0.0.1", port)
        await ami.login(r, w, "portal_ro", "s3cr3t")
        with pytest.raises(ami.AmiError) as e:
            await ami.listen(r, w, on_event)
        assert e.value.code == "closed" and "Ping" in e.value.message
        w.close()
        srv.close()
    asyncio.run(flow())
    assert len(seen) == len(events("02-in-day-601-answered.jsonl")) and seen[0]["Event"] == "Newchannel"
    assert [e for e in seen if e["Event"] == "Cdr"][0]["did"] == ["+97221110000", "+97221110000"]                 # repeated keys came back as the recording has them


# ---------- the tunnel account ----------

def test_the_tunnel_pins_the_host_key_allows_only_the_ami_port_and_the_listener_runs_through_it(monkeypatch):
    private, public = keys.generate(keys.COMMENT_AMI)
    other_private, _ = keys.generate()
    replay = events("02-in-day-601-answered.jsonl")

    class Srv(asyncssh.SSHServer):
        def connection_requested(self, dest_host, dest_port, orig_host, orig_port):
            if (dest_host, dest_port) != ("127.0.0.1", 5038):
                return False                                          # like `permitopen`
            return lambda r, w: fake_ami(r, w, replay=replay)

    async def flow():
        import tempfile
        hk = asyncssh.generate_private_key("ssh-ed25519")
        auth = tempfile.NamedTemporaryFile("w", suffix=".keys", delete=False)
        auth.write(public + "\n")
        auth.close()
        server = await asyncssh.listen("127.0.0.1", 0, server_factory=Srv, server_host_keys=[hk], authorized_client_keys=auth.name)
        port = server.sockets[0].getsockname()[1]
        host_pub = hk.export_public_key().decode().strip()
        try:
            conn, r, w = await ami.open_tunnel("127.0.0.1", port, "portalami", private, host_pub)
            await ami.login(r, w, "portal_ro", "s3cr3t")
            got = []

            async def on_event(e):
                got.append(e["Event"])
            with pytest.raises(ami.AmiError):
                await ami.listen(r, w, on_event)
            conn.close()
            codes = {}
            for name, args in (("host", ("127.0.0.1", port, "portalami", private, asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip())),
                               ("auth", ("127.0.0.1", port, "portalami", other_private, host_pub)), ("down", ("127.0.0.1", 1, "portalami", private, host_pub))):
                with pytest.raises(ami.AmiError) as e:
                    await ami.open_tunnel(*args)
                codes[name] = e.value.code
            monkeypatch.setattr(ami, "AMI_PORT", 22)               # another port: the account refuses it
            with pytest.raises(ami.AmiError) as e:
                await ami.open_tunnel("127.0.0.1", port, "portalami", private, host_pub)
            codes["port"] = e.value.code
            return got, codes
        finally:
            server.close()
            await server.wait_closed()
            Path(auth.name).unlink(missing_ok=True)
    got, codes = asyncio.run(flow())
    assert got[0] == "Newchannel" and len(got) == len(replay)
    assert codes == {"host": "host_key", "auth": "ssh_auth", "down": "unreachable", "port": "tunnel"}


def test_authorized_line_has_the_restrictions_the_pbx_expects():
    _private, public = keys.generate(keys.COMMENT_AMI)
    line = ami.authorized_line(public)
    assert line.startswith('from="172.18.100.53",restrict,port-forwarding,permitopen="127.0.0.1:5038",command="/bin/false" ssh-ed25519 ') and line.endswith("servicedesk-portal-ami")


def test_real_security_events_are_skipped_by_the_call_assembler():
    """AMI class `security` (PBX report 2026-11-11 security-feed): `portal_ro` now reads it, the call assembler must ignore these events (they are not calls)."""
    import json
    from pathlib import Path
    from app.services.pbx.ami_calls import Assembler
    rows = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "pbx_ami" / "17-security-events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert {r["Event"] for r in rows} == {"SuccessfulAuth", "ChallengeSent", "ChallengeResponseFailed", "InvalidAccountID"}
    a = Assembler()
    assert all(a.feed(r) == [] for r in rows) and not a.calls
    assert not any(k for r in rows for k in r if k in ("Secret", "Password")) and all(r.get("UsingPassword", "<masked>") == "<masked>" for r in rows)
