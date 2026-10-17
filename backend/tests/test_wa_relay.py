"""
«בוט טכנאים» (services/wa_relay/*, routers/wa_relay.py, docs/WA_RELAY.md): customers pick a technician, the technician
agrees, photos and messages pass both ways through the bot — the technician's number never reaches the customer.
Runs the engine with an offline provider (nothing leaves the server). The test holds the bot's Redis lock so the dev
worker does not touch its rows; test rows (customers 97258…, technicians 97259…, users rbactest_wr*) are removed after.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select, update

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_group import UserGroup
from app.models.wa_relay import WrEvent, WrFile, WrInbound, WrSession, WrSettings, WrTechnician
from app.services.wa_relay import state
from app.services.wa_relay.engine import RelayEngine, norm, render, tech_alias
from app.services.wa_relay.flow_config import normalize_flow, validate_flow
from app.services.whatsapp.providers import MetaProvider, SimulatorProvider

PREFIX = "rbactest_wr"
CLIENT = "97258000"
TECH = "97259000"
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 100).decode()


class FakeMeta(SimulatorProvider):
    """Offline, but looks like Meta to the engine (templates outside the 24-hour window)."""
    name = "meta"


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            sids = select(WrSession.id).where(WrSession.client_phone.like(f"%{CLIENT}%"))
            await db.execute(delete(WrEvent).where(WrEvent.session_id.in_(sids)))
            await db.execute(delete(WrEvent).where(WrEvent.phone.like(f"%{CLIENT}%") | WrEvent.phone.like(f"%{TECH}%")))
            await db.execute(delete(WrFile).where(WrFile.session_id.in_(sids)))
            await db.execute(delete(WrInbound).where(WrInbound.phone.like(f"%{CLIENT}%") | WrInbound.phone.like(f"%{TECH}%")
                                                     | WrInbound.phone.like("simt%")))
            await db.execute(delete(WrEvent).where(WrEvent.phone.like("simt%")))
            await db.execute(delete(WrSession).where(WrSession.client_phone.like(f"%{CLIENT}%")))
            await db.execute(delete(WrTechnician).where(WrTechnician.phone.like(f"{TECH}%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            g = UserGroup(name=PREFIX + "_g", permissions=normalize_permissions({"wa_relay.journal": "write", "wa_relay.settings": "write"}))
            none = UserGroup(name=PREFIX + "_none", permissions=normalize_permissions({}))
            db.add_all([g, none])
            await db.flush()
            users = [User(username=f"{PREFIX}_{i}", email=f"{PREFIX}_{i}@example.com", full_name=f"טכנאי {i}",
                          hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id) for i in range(3)]
            outsider = User(username=PREFIX + "_x", email=PREFIX + "_x@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"),
                            group_id=none.id)
            db.add_all([*users, outsider])
            await db.flush()
            # order -2 / -1: the test technicians come first even when the dev database has its own technicians
            techs = [WrTechnician(user_id=u.id, display_name=n, phone=f"{TECH}{i:04d}", order=i - 2)
                     for i, (u, n) in enumerate(zip(users[:2], ["אבי", "בני"]))]
            db.add_all(techs)
            await db.commit()
            return ([str(t.id) for t in techs], [str(u.id) for u in users], security.create_user_token(users[0]),
                    security.create_user_token(outsider))
    try:
        app_client.portal.call(cleanup)
        tech_ids, user_ids, token, outsider = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    lock = state.lock()
    for _ in range(30):
        if lock:
            break
        import time
        time.sleep(1)
        lock = state.lock()
    yield {"client": app_client, "techs": tech_ids, "users": user_ids, "h": {"Authorization": f"Bearer {token}"},
           "outsider": {"Authorization": f"Bearer {outsider}"}}
    if lock:
        state.unlock(lock)
    app_client.portal.call(cleanup)


def snap(**over):
    flow = normalize_flow({})
    for path, value in over.items():
        a, b = path.split("__")
        flow[a][b] = value
    return {"flow": flow, "bot_name": "בוט"}


class Run:
    """Feeds messages [(from, text | ("image", caption))] through the engine; keeps the provider's outbox."""

    def __init__(self, ctx, s=None, provider=None):
        self.c = ctx["client"]
        self.s = s or snap()
        self.p = provider or SimulatorProvider()
        self.n = 0

    def __call__(self, *msgs, before=None, timers=False):
        async def go():
            async with AsyncSessionLocal() as db:
                for frm, m in msgs:
                    self.n += 1
                    kind, text, media = ("text", m, None) if isinstance(m, str) else ("image", m[1], {"data": PNG, "mime": "image/png", "filename": "p.png"})
                    db.add(WrInbound(provider="simulator", message_id=f"t-{datetime.now().timestamp()}-{self.n}", phone=frm,
                                     profile_name="דנה" if frm.startswith(CLIENT) else None, kind=kind, text=text, media=media))
                await db.commit()

                def work(sess):
                    if before:
                        before(sess)
                        sess.commit()
                    e = RelayEngine(sess, self.s, self.p)
                    e.simulator = self.p if isinstance(self.p, SimulatorProvider) and self.p.name == "simulator" else e.simulator
                    e.process_all()
                    return e
                return await db.run_sync(work)
        return self.c.portal.call(go)

    def to(self, address):
        return [o for o in self.p.outbox if o["to"] == address]

    def texts(self, address):
        return [o.get("text") or o.get("caption") or "" for o in self.to(address)]


def session_of(ctx, phone):
    async def go():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(WrSession).where(WrSession.client_phone == phone).order_by(WrSession.started_at.desc()))).scalars().first()
    return ctx["client"].portal.call(go)


def kinds(ctx, sid, party=None):
    async def go():
        async with AsyncSessionLocal() as db:
            q = select(WrEvent).where(WrEvent.session_id == sid, WrEvent.direction == "out")
            if party:
                q = q.where(WrEvent.party == party)
            return [e.kind.split(":", 1)[1] for e in (await db.execute(q.order_by(WrEvent.id))).scalars() if e.kind.startswith("message:")]
    return ctx["client"].portal.call(go)


def shift(ctx, sid, **fields):
    """Moves the session's timestamps back (fields = seconds ago)."""
    async def go():
        async with AsyncSessionLocal() as db:
            t = datetime.now(timezone.utc)
            await db.execute(update(WrSession).where(WrSession.id == sid).values({k: t - timedelta(seconds=v) for k, v in fields.items()}))
            await db.commit()
    ctx["client"].portal.call(go)


def close_all(ctx):
    async def go():
        async with AsyncSessionLocal() as db:
            await db.execute(update(WrSession).where(WrSession.client_phone.like(f"%{CLIENT}%"), WrSession.status.notin_(("closed",)))
                             .values(status="closed", close_reason="test"))
            await db.execute(update(WrTechnician).where(WrTechnician.phone.like(f"{TECH}%")).values(available=True, active=True, last_inbound_at=None))
            await db.commit()
    ctx["client"].portal.call(go)


T0, T1 = f"{TECH}0000", f"{TECH}0001"


def test_flow_config_and_helpers():
    f = normalize_flow({"photos": {"max_photos": 99, "kinds": ["bogus"]}, "commands": {"yes": []}, "timers": {"consent_seconds": 1}})
    assert f["photos"]["max_photos"] == 20 and f["photos"]["kinds"] == ["image"] and f["commands"]["yes"] == ["כן"]
    assert f["timers"]["consent_seconds"] == 15 and "tech_consent" in f["messages"]
    bad = normalize_flow({"commands": {"available": ["כן"]}, "services": {"photos_to_tech": {"enabled": False}},
                          "templates": {"enabled": True, "name": ""}})
    problems = " ".join(validate_flow(bad))
    assert "כן" in problems and "שירות" in problems and "תבנית" in problems
    assert norm("  סיימתי!! ") == "סיימתי" and render("{tech_name} {nope}", {"tech_name": "אבי"}) == "אבי {nope}"
    # the technician's phone is never a placeholder
    assert "tech_phone" not in render.__globals__["PLACEHOLDERS"]


def test_full_flow_photos_and_both_ways(ctx):
    close_all(ctx)
    run, c = Run(ctx), f"{CLIENT}0001"
    run((c, "שלום"))
    sess = session_of(ctx, c)
    assert sess.status == "menu" and run.to(c)[0]["buttons"] == [("שליחת תמונות לטכנאי", "שליחת תמונות לטכנאי")]
    run((c, "שליחת תמונות לטכנאי"))
    techs_msg = run.to(c)[-1]
    assert [b[1] for b in techs_msg["buttons"]][:2] == ["אבי", "בני"] and "1. אבי" in techs_msg["text"]
    run((c, "1"))
    sess = session_of(ctx, c)
    assert sess.status == "waiting_tech" and sess.tech_name == "אבי"
    consent = run.to(T0)[-1]
    assert consent["buttons"] == [("כן", "כן"), ("לא", "לא")] and "דנה" in consent["text"] and "0580000001" in consent["text"]
    run((T0, "כן"))
    assert session_of(ctx, c).status == "collecting" and "ממתין/ה לתמונות" in run.texts(c)[-1]
    run((c, ("image", "הנזילה")), (c, "זה בחדר האמבטיה"), (c, ("image", None)), (c, "סיימתי"))
    sess = session_of(ctx, c)
    assert sess.status == "open" and sess.photos == 2 and sess.forwarded == 3
    to_tech = run.to(T0)
    assert any("דנה שלח/ה 2 תמונות" in (o.get("text") or "") for o in to_tech)
    assert [o.get("image") for o in to_tech if o.get("image")] == ["p.png", "p.png"]
    assert any(o.get("text") == "דנה: זה בחדר האמבטיה" for o in to_tech) and any(o.get("caption") == "הנזילה" for o in to_tech)
    assert "הועברו" in run.texts(c)[-1]
    # from now on both ways at once
    run((T0, "אגיע מחר בבוקר"), (c, "תודה!"))
    assert run.texts(c)[-1] == "אבי: אגיע מחר בבוקר" and run.texts(T0)[-1] == "דנה: תודה!"
    # the files of the channel
    async def files():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(WrFile.status, WrFile.data.is_(None)).where(WrFile.session_id == sess.id))).all()
    # the content is kept with the channel (owner 2026-10-17) — «ניקוי קבצים» removes old content
    assert sorted(ctx["client"].portal.call(files)) == [("sent", False), ("sent", False)]
    # privacy: the technician's number never reached the customer
    assert not any(T0 in json.dumps(o, ensure_ascii=False) or "0590000000" in json.dumps(o, ensure_ascii=False) for o in run.to(c))
    # the technician closes → both told; the next customer message starts over
    run((T0, "סגירה"))
    assert session_of(ctx, c).status == "closed" and "הסתיימה" in run.texts(c)[-1] and "נסגר" in run.texts(T0)[-1]
    run((c, "עוד שאלה"))
    assert session_of(ctx, c).status == "menu"


def test_busy_decline_and_no_channel(ctx):
    close_all(ctx)
    run = Run(ctx)
    a, b = f"{CLIENT}0002", f"{CLIENT}0003"
    run((a, "היי"), (a, "1"), (a, "1"))
    assert session_of(ctx, a).status == "waiting_tech"
    run((b, "היי"), (b, "1"), (b, "1"))
    assert session_of(ctx, b).status == "choosing" and "עסוק/ה" in run.texts(b)[-1]
    run((b, "בני"))
    assert session_of(ctx, b).status == "waiting_tech"
    run((T1, "לא"))
    assert session_of(ctx, b).status == "declined" and "לא זמין/ה" in run.texts(b)[-1]
    # a client message while waiting is not passed; «ביטול» cancels and tells the technician
    run((a, "?"), (a, "ביטול"))
    assert session_of(ctx, a).status == "cancelled" and "ביטל/ה" in run.texts(T0)[-1]
    # a technician without a channel
    run((T0, "שלום"))
    assert "אין ערוץ פתוח" in run.texts(T0)[-1]
    # «לא זמין» hides the technician from the list
    run((T1, "לא זמין"), (a, "שוב"), (a, "1"))
    titles = [x[1] for x in run.to(a)[-1]["buttons"]]
    assert titles[0] == "אבי" and "בני" not in titles
    run((T1, "זמין"))


def test_consent_reminder_and_no_answer(ctx):
    close_all(ctx)
    run, c = Run(ctx), f"{CLIENT}0004"
    run((c, "היי"), (c, "1"), (c, "2"))
    sess = session_of(ctx, c)
    shift(ctx, sess.id, consent_asked_at=61)
    run()
    assert "מנסים ליצור קשר" in run.texts(c)[-1] and "תזכורת" in run.texts(T1)[-1]
    shift(ctx, sess.id, consent_reminded_at=61)
    run()
    assert session_of(ctx, c).status == "no_answer" and "לא זמין/ה" in run.texts(c)[-1] and "בוטלה" in run.texts(T1)[-1]


def test_inactivity_question_auto_send_and_close(ctx):
    close_all(ctx)
    run, c = Run(ctx), f"{CLIENT}0005"
    run((c, "היי"), (c, "1"), (c, "1"), (T0, "כן"), (c, ("image", None)))
    sess = session_of(ctx, c)
    assert sess.status == "collecting"
    shift(ctx, sess.id, nudge_due_at=1)
    run()
    assert run.to(c)[-1]["buttons"] == [("סיימתי", "סיימתי"), ("ביטול", "ביטול")]
    shift(ctx, sess.id, last_activity_at=11 * 60)
    run()
    sess = session_of(ctx, c)
    # the waiting photo went to the technician by itself, then «close?»
    assert sess.status == "open" and sess.close_asked_at is not None
    assert any(o.get("image") for o in run.to(T0)) and "לסגור את הערוץ" in run.texts(T0)[-1]
    run((T0, "לא"))
    assert session_of(ctx, c).close_asked_at is None and "נשאר פתוח" in run.texts(T0)[-1]
    shift(ctx, sess.id, last_activity_at=11 * 60)
    run()
    run((T0, "כן"))
    assert session_of(ctx, c).status == "closed" and "הסתיימה" in run.texts(c)[-1]
    # no answer to «close?» → closed by itself after close_answer_minutes
    run((c, "היי"), (c, "1"), (c, "1"), (T0, "כן"), (c, "סיימתי"), (c, "טקסט"), (c, "סיימתי"))
    sess = session_of(ctx, c)
    assert sess.status == "open"
    shift(ctx, sess.id, last_activity_at=11 * 60)
    run()
    shift(ctx, sess.id, last_activity_at=45 * 60, close_asked_at=31 * 60)
    run()
    assert session_of(ctx, c).status == "closed" and session_of(ctx, c).close_reason == "auto"


def test_photo_limit_and_unsupported(ctx):
    close_all(ctx)
    run, c = Run(ctx, s=snap(photos__max_photos=2)), f"{CLIENT}0006"
    run((c, "היי"), (c, "1"), (c, "1"), (T0, "כן"), (c, ("image", None)), (c, ("image", None)), (c, ("image", None)))
    assert session_of(ctx, c).photos == 2 and "עד 2 תמונות" in run.texts(c)[-1]
    run((c, "ביטול"))
    assert session_of(ctx, c).status == "closed" and "סגר/ה את השיחה" in run.texts(T0)[-1]


def test_template_outside_the_24_hour_window(ctx):
    close_all(ctx)
    s = snap(templates__enabled=True, templates__name="tech_request", templates__params=["{client_name}", "{ref}"])
    run, c = Run(ctx, s=s, provider=FakeMeta()), f"{CLIENT}0007"
    run((c, "היי"), (c, "1"), (c, "1"))
    tpl = run.to(T0)[-1]
    assert tpl["template"] == "tech_request" and tpl["params"][0] == "דנה" and tpl["params"][1].startswith("T")
    # the template's quick reply comes back as a "button" message with its text
    msgs, _ = MetaProvider.parse({"entry": [{"changes": [{"value": {"messages": [{"id": "x1", "from": T0, "type": "button",
                                                                                   "button": {"text": "כן", "payload": "כן"}}]}}]}]})
    assert msgs[0].kind == "text" and msgs[0].text == "כן"
    run((T0, "כן"))
    assert session_of(ctx, c).status == "collecting"
    # inside the window (the technician wrote just now) → normal buttons
    run((c, "ביטול"), (c, "היי"), (c, "1"), (c, "1"))
    assert run.to(T0)[-1].get("buttons") == [("כן", "כן"), ("לא", "לא")]


def test_simulator_technician_alias(ctx):
    close_all(ctx)
    run, c = Run(ctx), f"sim{CLIENT}0008"

    async def alias():
        async with AsyncSessionLocal() as db:
            return tech_alias(await db.get(WrTechnician, __import__("uuid").UUID(ctx["techs"][0])))
    al = ctx["client"].portal.call(alias)
    run((c, "היי"), (c, "1"), (c, "1"))
    assert session_of(ctx, c).tech_address == al and run.to(al) and not run.to(T0)     # the real number is never used
    run((al, "כן"))
    assert session_of(ctx, c).status == "collecting"


def test_split_by_number():
    payload = {"object": "whatsapp_business_account", "entry": [{"id": "w", "changes": [
        {"field": "messages", "value": {"metadata": {"phone_number_id": "111"}, "messages": [{"id": "a", "from": "1", "type": "text", "text": {"body": "x"}}]}},
        {"field": "messages", "value": {"metadata": {"phone_number_id": "222"}, "messages": [{"id": "b", "from": "2", "type": "text", "text": {"body": "y"}}]}},
    ]}]}
    parts = MetaProvider.split_by_number(payload)
    assert set(parts) == {"111", "222"}
    assert [m.message_id for m in MetaProvider.parse(parts["222"])[0]] == ["b"]


def test_api_settings_technicians_and_permissions(ctx):
    cl, h = ctx["client"], ctx["h"]
    assert cl.get("/api/wa-relay/settings", headers=ctx["outsider"]).status_code == 403
    assert cl.get("/api/wa-relay/sessions", headers=ctx["outsider"]).status_code == 403
    s = cl.get("/api/wa-relay/settings", headers=h).json()
    assert s["webhook_path"].startswith("/api/wa-relay/webhook/") and "tech_consent" in {m["key"] for m in s["catalog"]["messages"]}
    keep = {k: s[k] for k in ("enabled", "provider", "meta_phone_number_id", "meta_waba_id", "meta_verify_token", "meta_api_version",
                              "meta_reuse_ticket_bot", "display_phone", "bot_name", "alert_emails", "flow")}
    bad = {**keep, "flow": {**s["flow"], "commands": {**s["flow"]["commands"], "available": ["כן"]}}}
    assert cl.put("/api/wa-relay/settings", headers=h, json=bad).status_code == 422
    assert cl.put("/api/wa-relay/settings", headers=h, json={**keep, "provider": "meta", "meta_phone_number_id": ""}).status_code == 422
    assert cl.put("/api/wa-relay/settings", headers=h, json=keep).status_code == 200
    before = cl.get("/api/wa-relay/technicians", headers=h).json()
    mine = [t for t in before if t["phone"].startswith(TECH)]
    assert [t["display_name"] for t in mine] == ["אבי", "בני"] and all("in_window" in t for t in mine)
    # the PUT keeps the given order; the test technicians keep theirs (first)
    others = [{k: t[k] for k in ("user_id", "display_name", "phone", "active", "available", "order")} for t in before if not t["phone"].startswith(TECH)]
    body = others + [{"user_id": t["user_id"], "display_name": t["display_name"], "phone": t["phone"], "active": t["active"],
                      "available": t["available"], "order": t["order"]} for t in mine]
    dup = body + [{"user_id": ctx["users"][2], "display_name": "גדי", "phone": "0590000000", "active": True, "available": True, "order": 9}]
    r = cl.put("/api/wa-relay/technicians", headers=h, json=dup)
    assert r.status_code == 422 and "פעמיים" in r.json()["detail"]
    ok = body + [{"user_id": ctx["users"][2], "display_name": "גדי", "phone": "0590000099", "active": True, "available": True, "order": 9}]
    r = cl.put("/api/wa-relay/technicians", headers=h, json=ok)
    assert r.status_code == 200 and any(t["phone"] == f"{TECH}0099" for t in r.json())
    r = cl.put("/api/wa-relay/technicians", headers=h, json=body)
    assert not any(t["phone"] == f"{TECH}0099" for t in r.json())
    # the simulator stores a message "from" a technician under its alias, never its number
    r = cl.post("/api/wa-relay/simulator/send", headers=h, data={"technician_id": ctx["techs"][0], "text": "בדיקה"})
    assert r.status_code == 200 and r.json()["address"].startswith("simt")
    assert cl.get("/api/wa-relay/status", headers=h).json()["technicians"] >= 2


def test_open_channel_reminder_files_kept_stats_and_purge(ctx):
    """Owner 2026-10-17: in an open channel, after a quiet moment, «the channel is open — press «סגירה»» with the button;
    every file of the channel is kept with its content and its sender; the bot's counters; «ניקוי קבצים» before a date;
    the limits (typed by hand; from Meta only with Meta)."""
    close_all(ctx)
    run, c = Run(ctx, s=snap(photos__collect_first=False)), f"{CLIENT}0091"
    run((c, "שלום"))
    run((c, "שליחת תמונות לטכנאי"))
    run((c, "1"))
    run((T0, "כן"))
    sess = session_of(ctx, c)
    assert sess.status == "open" and sess.nudge_due_at is not None                 # counting from the opening
    run((c, ("image", "צילום")), (T0, ("image", None)))
    shift(ctx, sess.id, nudge_due_at=1)
    run(timers=True)
    tip = run.to(T0)[-1]
    assert "פתוח" in tip["text"] and tip["buttons"] == [("סגירה", "סגירה")]
    assert not any("פתוחה" in (o.get("text") or "") for o in run.to(c))              # the customer's reminder is off by default
    assert session_of(ctx, c).nudge_due_at is None                                   # once per quiet moment

    async def files():
        async with AsyncSessionLocal() as db:
            return sorted((f.sender, f.status, f.data is not None) for f in (await db.execute(select(WrFile).where(WrFile.session_id == sess.id))).scalars())
    assert ctx["client"].portal.call(files) == [("client", "sent", True), ("tech", "sent", True)]

    h = ctx["h"]
    st = ctx["client"].get("/api/wa-relay/stats", headers=h).json()
    assert {"h24", "today", "d7", "d30", "month", "total", "templates_24h", "template_people_24h"} <= set(st["counts"])
    assert st["files"]["with_content"] >= 2 and st["files"]["bytes"] > 0
    assert ctx["client"].get("/api/wa-relay/stats", headers=ctx["outsider"]).status_code == 403
    r = ctx["client"].put("/api/wa-relay/limits", headers=h, json={"daily_messages": 1000, "monthly_messages": 30000, "daily_people": 250})
    assert r.status_code == 200 and r.json()["limits"]["daily_messages"] == 1000
    rows = {x["key"]: x for x in ctx["client"].get("/api/wa-relay/stats", headers=h).json()["limits"]["rows"]}
    assert rows["daily_messages"]["limit"] == 1000 and rows["daily_people"]["source"] == "manual" and rows["monthly_messages"]["limit"] == 30000
    assert ctx["client"].post("/api/wa-relay/limits/meta", headers=h).status_code in (409, 502)   # Meta only (the test bot is not)
    ctx["client"].put("/api/wa-relay/limits", headers=h, json={})
    # «ניקוי קבצים» before a date: the test's files are moved to 2001 first — the purge never touches this server's real files
    async def to_2001():
        async with AsyncSessionLocal() as db:
            await db.execute(update(WrFile).where(WrFile.session_id == sess.id).values(created_at=datetime(2001, 1, 1, tzinfo=timezone.utc)))
            await db.commit()
    ctx["client"].portal.call(to_2001)
    tomorrow = "2001-06-01"
    assert ctx["client"].post("/api/wa-relay/files/purge", headers=h, json={"before": "2000-01-01"}).json()["files"] == 0
    r = ctx["client"].post("/api/wa-relay/files/purge", headers=h, json={"before": tomorrow})
    assert r.status_code == 200 and r.json()["files"] == 2
    assert ctx["client"].portal.call(files) == [("client", "sent", False), ("tech", "sent", False)]
    assert ctx["client"].post("/api/wa-relay/files/purge", headers=ctx["outsider"], json={"before": tomorrow}).status_code == 403
