"""The service `servicedesk-pbx` (python -m app.services.pbx.ami_service): keeps one AMI listener connected while the module and the listener are on, and
writes what it sees to `calls.ingest`. Settings are re-read every 30 s (a change = reconnect); a lost link is retried with a growing pause; the status goes to
Redis for the page. It never writes to the PBX (the AMI user cannot) and never logs the secret or the events (only counts)."""
import asyncio
import logging
import signal
from datetime import datetime, timezone

from app.db.session import AsyncSessionLocal
from app.models.pbx import PbxSettings
from app.services.mail2priority.settings_store import decrypt
from app.services.pbx import ami, calls, events
from app.services.pbx.ami_calls import Assembler

logger = logging.getLogger("servicedesk-pbx")
RECHECK = 30
BACKOFF = (5, 10, 20, 40, 60)


async def load_config() -> dict | None:
    """The settings the listener needs, or None when it must stay off (module off, demo mode, listener off, something missing)."""
    from app.routers.system import ModuleSettings
    from app.routers.backup import get_or_create_settings
    async with AsyncSessionLocal() as db:
        row = await db.get(PbxSettings, 1)
        modules = ModuleSettings.model_validate((await get_or_create_settings(db)).module_settings or {})
        if not (row and row.ami_enabled and not row.simulate and getattr(modules, "telephony", False)):
            return None
        key, secret = decrypt(row.ami_private_key_enc), decrypt(row.ami_secret_enc)
        if not (row.host and row.host_key and key and secret):
            return None
        return {"host": row.host, "port": row.ssh_port, "ssh_user": row.ami_ssh_user, "key": key, "host_key": row.host_key, "ami_user": row.ami_user, "secret": secret}


class Session:
    """One connection's worth of state: the assembler, counters, the status."""

    def __init__(self):
        self.asm, self.events, self.since, self.last_event = Assembler(), 0, datetime.now(timezone.utc), None

    async def on_event(self, event: dict) -> None:
        self.events += 1
        self.last_event = datetime.now(timezone.utc)
        for r in self.asm.feed(event):
            async with AsyncSessionLocal() as db:
                if "_drop" in r:
                    await calls.drop(db, r["_drop"])
                elif "_late_end" in r:
                    if await calls.late_end(db, r["_late_end"], r["ended_at"]) is None:
                        continue                                                      # no open row (the call was never recorded): nothing to publish
                else:
                    await calls.ingest(db, {**r, "source": "ami"})
                await db.commit()
            await events.publish()

    def status(self, state: str, error: str = "") -> dict:
        return {"state": state, "error": error, "since": self.since.isoformat(), "events": self.events, "last_event_at": self.last_event.isoformat() if self.last_event else None,
                "open_calls": len(self.asm.calls), "at": datetime.now(timezone.utc).isoformat()}


async def run_once(cfg: dict) -> None:
    """One connection until it ends or the settings change. Raises AmiError."""
    s = Session()
    await ami.set_status(s.status("connecting"))
    conn, reader, writer = await ami.open_tunnel(cfg["host"], cfg["port"], cfg["ssh_user"], cfg["key"], cfg["host_key"])
    try:
        await ami.login(reader, writer, cfg["ami_user"], cfg["secret"])
        await ami.set_status(s.status("connected"))
        beat = {"t": 0.0}

        async def alive():
            now = asyncio.get_running_loop().time()
            if now - beat["t"] > 15:
                beat["t"] = now
                await ami.set_status(s.status("connected"))

        async def watch_config():
            while True:
                await asyncio.sleep(RECHECK)
                if await load_config() != cfg:
                    raise ami.AmiError("config_changed")

        listener = asyncio.create_task(ami.listen(reader, writer, s.on_event, alive))
        watcher = asyncio.create_task(watch_config())
        done, pending = await asyncio.wait({listener, watcher}, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in done:
            t.result()
    finally:
        writer.close()
        conn.close()


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    attempt = 0
    while not stop.is_set():
        try:
            cfg = await load_config()
        except Exception:
            logger.exception("cannot read the settings")
            cfg = None
        if cfg is None:
            await ami.set_status({"state": "disabled", "at": datetime.now(timezone.utc).isoformat()})
            await _sleep(stop, RECHECK)
            continue
        try:
            run = asyncio.create_task(run_once(cfg))
            waiter = asyncio.create_task(stop.wait())
            await asyncio.wait({run, waiter}, return_when=asyncio.FIRST_COMPLETED)
            if stop.is_set():
                run.cancel()
                break
            waiter.cancel()
            run.result()
            attempt = 0
        except ami.AmiError as e:
            if e.code != "config_changed":
                logger.warning("AMI listener: %s %s", e.code, e.message)
                await ami.set_status({"state": "error", "error": e.code, "message": e.message, "at": datetime.now(timezone.utc).isoformat()})
                await _sleep(stop, BACKOFF[min(attempt, len(BACKOFF) - 1)])
                attempt += 1
        except Exception:
            logger.exception("AMI listener crashed")
            await ami.set_status({"state": "error", "error": "internal", "at": datetime.now(timezone.utc).isoformat()})
            await _sleep(stop, BACKOFF[min(attempt, len(BACKOFF) - 1)])
            attempt += 1
    await ami.set_status({"state": "stopped", "at": datetime.now(timezone.utc).isoformat()})


async def _sleep(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except asyncio.TimeoutError:
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncio.run(main())
