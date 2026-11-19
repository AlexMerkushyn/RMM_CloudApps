"""
«עוזר קולי» (services/voice_ai, routers/voice_ai.py, docs/asterisc/VOICE_AI.md). No network anywhere: the PBX is a scripted `Port`, speech is
FakeStt / FakeTts, Claude is a scripted dialog / extract function, Priority is a fake client. The settings row (id=1), the module switch and
everything the tests write («vai-test» users, calls of the test numbers) are put back / removed at the end.
"""
import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.pbx import PbxCall
from app.models.user import User
from app.models.user_group import UserGroup
from app.models.voice_ai import VoiceAiAudio, VoiceAiCall, VoiceAiPrompt, VoiceAiSettings
from app.services.mail2priority.priority_client import Contact, PriorityError
from app.services.pbx import calls as pbx_calls
from app.services.voice_ai import actions, audio, config, credit, local_speech, service, speech, store
from app.services.voice_ai.session import CallSession, Port
from app.services.voice_ai.speech import FakeStt, FakeTts

P = "vai-test"
PBX_IP = "10.99.0.7"
NUM = "0509990001"


# ------------------------------------------------------------------ pure parts

def test_normalize_defaults_and_bad_values():
    d = config.normalize(None)
    assert d["contexts"] == {"day": True, "night": False, "holiday": False} and d["ticket"]["dry_run"] is True and d["llm"]["model_live"] == "claude-opus-5-5"
    bad = config.normalize({"contexts": {"night": "yes"}, "llm": {"model_live": "gpt-5"}, "stt": {"provider": "x"}, "tts": {"provider": "azure", "voice": "evil'/>"},
                            "dialog": {"max_turns": 999, "vad_level": -5}, "azure_region": "west europe!", "alerts": {"emails": ["A@B.co", "bad", "a@b.co"]},
                            "ticket": {"unknown": "customer", "default_custname": "", "technician": "מעבדה"}, "texts": {"intro": "  ", "goodbye": "ביי"},
                            "retention_days": 1})
    assert bad["contexts"]["night"] is False and bad["llm"]["model_live"] == "claude-opus-5-5" and bad["stt"]["provider"] == "google"
    assert bad["tts"]["voice"] == "he-IL-HilaNeural" and bad["dialog"]["max_turns"] == 40 and bad["dialog"]["vad_level"] == 100
    assert bad["azure_region"] == "westeurope" and bad["alerts"]["emails"] == ["a@b.co"] and bad["retention_days"] == 7
    assert bad["ticket"]["unknown"] == "review" and bad["ticket"]["technician"] == "מעבדה"                          # «customer» needs a customer number
    assert bad["texts"]["intro"] == config.TEXTS["intro"]["text"] and bad["texts"]["goodbye"] == "ביי"
    assert config.normalize_ips(["176.88.15.10", "x", "176.88.15.10", " 10.0.0.1 "]) == ["176.88.15.10", "10.0.0.1"]


def test_greeting_prompt_and_numbers():
    cfg = config.normalize({})
    g = config.greeting(cfg, {"name": "דני", "company": "אלפא"}, "C")
    assert "דני" in g and "אלפא" in g and cfg["texts"]["notice"] in g
    assert cfg["texts"]["d_prompt"] in config.greeting(cfg, {}, "D") and cfg["texts"]["ask_unknown"] in config.greeting(cfg, {}, "C")
    sp = config.system_prompt(cfg, {}, "+972501234567", "שלום")
    assert "0 5 0 1 2 3 4 5 6 7" in sp and "Never give technical advice" in sp and "«שלום»" in sp
    extra = config.system_prompt({**cfg, "prompt_extra": "תמיד לשאול על מספר מחשב"}, {}, None, "x")
    assert "תמיד לשאול על מספר מחשב" in extra and "hidden number" in extra and extra.index("Limits") < extra.index("תמיד לשאול")


def test_audio_helpers():
    one_s = audio.tone(1000)
    assert len(one_s) == 16000 and audio.seconds(one_s) == 1.0
    assert abs(len(audio.resample(one_s, 8000, 16000)) - 32000) <= 4 and abs(len(audio.resample(audio.resample(one_s, 8000, 24000), 24000, 8000)) - 16000) <= 6
    pcm, rate = audio.from_wav(audio.to_wav(one_s))
    assert pcm == one_s and rate == 8000
    with pytest.raises(ValueError):
        audio.from_wav(b"not a wav")
    v = audio.Vad(450)
    assert not v.loud(audio.silence(20)) and v.loud(audio.tone(20, level=6000))
    assert [v.feed(audio.tone(20, level=6000)) for _ in range(3)] == [False, False, True]
    assert len(audio.ulaw_to_pcm(b"\xff\x7f")) == 4 and all(len(f) == audio.FRAME_BYTES for f in audio.frames(b"\x01" * 700))


# ------------------------------------------------------------------ the call

def speech_frames(seconds_: float) -> list[bytes]:
    return list(audio.frames(audio.tone(int(seconds_ * 1000), hz=300, level=5000)))


def quiet_frames(seconds_: float) -> list[bytes]:
    return list(audio.frames(audio.silence(int(seconds_ * 1000))))


class FakePort(Port):
    realtime = False

    def __init__(self, script: list[bytes], during_play: list[bytes] = ()):
        self.script, self.during, self.sent, self.hung = list(script), list(during_play), 0, False

    async def read(self):
        return self.script.pop(0) if self.script else None

    def drain(self):
        out, self.during = self.during[:5], self.during[5:]
        return out

    async def send(self, frame):
        self.sent += 1

    async def hangup(self):
        self.hung = True


class FakeDialog:
    """Scripted Claude: each turn = (sentences, tools)."""

    def __init__(self, turns):
        self.turns, self.seen = list(turns), []
        self.usage = {"input": 10, "output": 5, "requests": 0, "ms": 7}

    async def turn(self, text, on_sentence, on_tool):
        self.seen.append(text)
        sentences, tools = self.turns.pop(0) if self.turns else (["?"], [])
        for s in sentences:
            await on_sentence(s)
        used, end = [], False
        for name, args in tools:
            used.append((name, args))
            if name == "end_call":
                end = True
            else:
                await on_tool(name, args)
        return {"text": " ".join(sentences), "tools": used, "end": end}


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture(autouse=True)
def _own_credit_keys(monkeypatch):
    """Every Claude answer / credit error of a test writes the credit state and the spend counters to Redis: test keys, never the portal's."""
    tag = f"test:{uuid.uuid4().hex[:8]}:"
    monkeypatch.setattr(credit, "KEY", tag + "voice_ai:credit")
    monkeypatch.setattr(credit, "SPEND", tag + "voice_ai:spend:")
    monkeypatch.setitem(credit._last, "state", None)
    yield tag

    async def clean():
        async with store.redis() as r:
            keys = [k async for k in r.scan_iter(match=tag + "*")]
            if keys:
                await r.delete(*keys)
    try:
        run(clean())
    except Exception:
        pass


def test_session_mode_d_records_the_message():
    cfg = config.normalize({})
    port = FakePort(quiet_frames(0.5) + speech_frames(2.0) + quiet_frames(4.2) + quiet_frames(1))
    tts = FakeTts()
    s = CallSession({"mode": "D", "caller": NUM, "known": {}}, cfg, port, FakeStt(), tts)
    assert run(s.run()) == "done"
    r = s.result()
    assert s.end_reason == "message" and tts.said[:3] == config.greeting_parts(cfg, {}, "D") and tts.said[-1] == cfg["texts"]["d_thanks"]
    assert [t["role"] for t in r["transcript"]] == ["assistant", "assistant"] and r["metrics"]["seconds"] >= 6.5 and len(r["audio"]) > 0
    assert any(e["kind"] == "message" for e in r["events"]) and port.sent > 0
    # only the message goes to speech-to-text: its place in the recording, the quiet edges cut (2026-11-19: the greeting's silence spoilt Whisper)
    a, b = r["metrics"]["message"]
    assert 6.0 <= b - a <= 6.5 and b <= audio.seconds(r["audio"]) + 0.01 and a >= 0.25        # 240 ms before the speech are kept
    msg = actions.message_audio(r["audio"], r["metrics"])
    assert 2.0 <= audio.seconds(msg) <= 2.7


def test_session_mode_d_known_caller_is_asked_who_they_are():
    """Owner 2026-11-19: a known number in D — «האם אני מדברת עם {name} מ{company}?»; «כן» → only the problem, anything else → the full prompt."""
    cfg = config.normalize({})
    t = cfg["texts"]
    known = {"name": "אלכס", "company": "CloudApps"}
    answer = quiet_frames(0.3) + speech_frames(0.6) + quiet_frames(0.9)
    message = quiet_frames(0.5) + speech_frames(2.0) + quiet_frames(4.2) + quiet_frames(1)

    def call(stt, script):
        tts = FakeTts()
        s = CallSession({"mode": "D", "caller": NUM, "known": known}, cfg, FakePort(script), stt, tts)
        assert run(s.run()) == "done" and s.end_reason == "message"
        return s, tts, s.result()

    s, tts, r = call(FakeStt(["כן, זה אני"]), answer + message)
    assert tts.said[2] == "האם אני מדברת עם אלכס מ-CloudApps?" and tts.said[3] == t["d_prompt_known"] and t["d_prompt"] not in tts.said
    assert r["metrics"]["identity"] == "yes" and {"role": "caller", "text": "כן, זה אני"} in [{k: x[k] for k in ("role", "text")} for x in r["transcript"]]
    a, b = r["metrics"]["message"]
    assert a > 1.8 and 6.0 <= b - a <= 6.5                                   # the answer is not part of the message
    for stt, why in ((FakeStt(["לא, זה דני"]), "no"), (FakeStt(["מה?"]), "unclear"), (FakeStt(fail=True), "error")):
        s, tts, r = call(stt, answer + message)
        assert tts.said[3] == t["d_prompt"] and r["metrics"]["identity"] == why
    s, tts, r = call(FakeStt(["כן"]), quiet_frames(7.1) + message)          # no answer
    assert tts.said[3] == t["d_prompt"] and r["metrics"]["identity"] == "silence" and s.stt.calls == 0
    for who in ({"company": "CloudApps"}, {}):                                # only the company, or nothing known: as before, no question
        tts = FakeTts()
        s = CallSession({"mode": "D", "caller": NUM, "known": who}, cfg, FakePort(message), FakeStt(["כן"]), tts)
        assert run(s.run()) == "done" and tts.said[2] == t["d_prompt"] and s.result()["metrics"]["identity"] is None and s.stt.calls == 0


def test_yes_no_answers():
    assert [config.yes_no(x) for x in ("כן", "כֵּן כן", "נכון", "Yes", "בדיוק, אני")] == [True] * 5
    assert [config.yes_no(x) for x in ("לא", "לא, זה דני", "כן... לא", "No")] == [False] * 4
    assert [config.yes_no(x) for x in ("", "מה?", "אני מהמשרד")] == [None] * 3


def test_message_audio_without_or_with_a_bad_mark():
    pcm = audio.silence(20000) + audio.tone(3000, hz=300, level=5000) + audio.silence(4000)
    assert 3.0 <= audio.seconds(actions.message_audio(pcm, {})) <= 3.7                      # an older call: the whole recording, edges cut
    assert 3.0 <= audio.seconds(actions.message_audio(pcm, {"message": ["x", None]})) <= 3.7
    assert 3.0 <= audio.seconds(actions.message_audio(pcm, {"message": [99, 120]})) <= 3.7   # outside the recording: ignored
    quiet = audio.silence(5000)
    assert actions.message_audio(quiet, {"message": [1, 3]}) == quiet[16000:48000]           # nothing loud: the marked part as it is


def test_session_mode_d_nothing_said_and_hangup():
    cfg = config.normalize({})
    s = CallSession({"mode": "D"}, cfg, FakePort(quiet_frames(8.1) + quiet_frames(8.1)), FakeStt(), FakeTts())
    assert run(s.run()) == "done" and s.end_reason == "no_message" and s.result()["metrics"]["message"] is None
    s2 = CallSession({"mode": "D"}, cfg, FakePort(speech_frames(1.5)), FakeStt(), FakeTts())          # hung up in the middle of the message
    assert run(s2.run()) == "done" and s2.hung_up and s2.end_reason == "caller_hangup" and len(s2.result()["audio"]) == 1.5 * 16000


def test_session_mode_c_dialog_opens_the_ticket():
    cfg = config.normalize({})
    script = []
    for _ in range(3):
        script += quiet_frames(0.3) + speech_frames(1.0) + quiet_frames(0.9)
    dialog = FakeDialog([(["תודה דני. מה הבעיה?"], []),
                         (["הבנתי, השרת לא עולה. לחזור למספר שממנו התקשרתם?"], []),
                         (["פתחתי קריאה דחופה.", "טכנאי יחזור אליכם בהקדם, יום טוב."],
                          [("open_ticket", {"caller_name": "דני", "company": "אלפא", "problem": "השרת לא עולה", "details": "השרת במשרד לא עולה מהבוקר",
                                            "callback_number": "0501234567", "email": "", "urgent": True}), ("end_call", {"reason": "done"})])])
    tts = FakeTts()
    s = CallSession({"mode": "C", "caller": NUM, "known": {"name": "דני", "company": "אלפא"}}, cfg, FakePort(script), FakeStt(["כן זה דני", "השרת לא עולה", "כן"]), tts,
                    dialog_factory=lambda system: dialog)
    assert run(s.run()) == "done"
    r = s.result()
    assert dialog.seen == ["כן זה דני", "השרת לא עולה", "כן"] and s.end_reason == "done"
    assert r["fields"]["urgent"] is True and r["fields"]["subject"] == "השרת לא עולה" and r["fields"]["from"] == "dialog"
    assert [t["role"] for t in r["transcript"]][:3] == ["assistant", "caller", "assistant"] and r["metrics"]["turns"] == 3
    assert "דני" in tts.said[2] and r["transcript"][0]["text"] == config.greeting(cfg, {"name": "דני", "company": "אלפא"}, "C")
    assert tts.said[-1] == "טכנאי יחזור אליכם בהקדם, יום טוב."


def test_session_mode_c_silence_and_errors():
    cfg = config.normalize({"dialog": {"no_input_s": 3}})
    s = CallSession({"mode": "C"}, cfg, FakePort(quiet_frames(3.1) * 3), FakeStt(), FakeTts(), dialog_factory=lambda system: FakeDialog([]))
    assert run(s.run()) == "done" and s.end_reason == "silence"
    # speech-to-text down: on_error=record → the caller leaves a message instead
    script = quiet_frames(0.2) + speech_frames(1.0) + quiet_frames(1.0) + quiet_frames(0.2) + speech_frames(2.0) + quiet_frames(4.1) + quiet_frames(1)
    s = CallSession({"mode": "C"}, cfg, FakePort(script), FakeStt(fail=True), FakeTts(), dialog_factory=lambda system: FakeDialog([]))
    assert run(s.run()) == "done" and s.switched and s.end_reason == "error_message" and "fake STT failure" in s.fallback_reason
    # on_error=shidurit → «fallback» (the dialplan sends the call to Shidurit)
    cfg2 = config.normalize({"on_error": "shidurit"})
    s = CallSession({"mode": "C"}, cfg2, FakePort(quiet_frames(0.2) + speech_frames(1.0) + quiet_frames(1.0)), FakeStt(fail=True), FakeTts(),
                    dialog_factory=lambda system: FakeDialog([]))
    assert run(s.run()) == "fallback" and s.end_reason == "error_shidurit"
    # the synthesizer down at the very start: nothing can be said → Shidurit
    s = CallSession({"mode": "D"}, cfg, FakePort(quiet_frames(1)), FakeStt(), FakeTts(fail=True))
    assert run(s.run()) == "fallback"


def test_session_barge_in_stops_the_assistant():
    cfg = config.normalize({})
    port = FakePort(quiet_frames(0.2) + speech_frames(1.0) + quiet_frames(1.0), during_play=speech_frames(0.24))            # 240 ms of speech over the greeting
    s = CallSession({"mode": "C"}, cfg, port, FakeStt(["שלום"]), FakeTts(),
                    dialog_factory=lambda system: FakeDialog([(["להתראות."], [("end_call", {"reason": "caller_request"})])]))
    assert run(s.run()) == "done" and s.metrics["interrupted"] == 1 and s.end_reason == "caller_request"


# ------------------------------------------------------------------ the database parts

@pytest.fixture()
def env(app_client):
    """The settings row and the module switch as the tests need them; everything is put back afterwards."""
    async def setup():
        async with AsyncSessionLocal() as db:
            from app.routers.backup import get_or_create_settings
            ss = await get_or_create_settings(db)
            saved_ms = dict(ss.module_settings or {})
            ss.module_settings = {**saved_ms, "voice_ai": True}
            row = await db.get(VoiceAiSettings, 1)
            saved = None if row is None else {c: getattr(row, c) for c in ("enabled", "mode", "config", "secrets_enc", "token_hash", "token_hint", "token_set_at", "allowed_ips", "updated_by")}
            if row is None:
                row = VoiceAiSettings(id=1)
                db.add(row)
            row.enabled, row.mode, row.config, row.allowed_ips = True, "C", config.normalize({}), [PBX_IP]
            store.write_secret(row, "anthropic", "sk-ant-test-0000")
            store.write_secret(row, "google", "AIza-test-0000")
            token = store.new_token(row)
            await db.commit()
            return saved_ms, saved, token

    async def teardown(saved_ms, saved):
        async with AsyncSessionLocal() as db:
            await db.execute(delete(VoiceAiCall).where(VoiceAiCall.caller.like("050999%")))
            await db.execute(delete(PbxCall).where(PbxCall.linkedid.like(P + "%")))
            from app.routers.backup import get_or_create_settings
            ss = await get_or_create_settings(db)
            ss.module_settings = saved_ms
            row = await db.get(VoiceAiSettings, 1)
            if saved is None:
                await db.delete(row)
            else:
                for k, v in saved.items():
                    setattr(row, k, v)
            await db.commit()
    saved_ms, saved, token = app_client.portal.call(setup)
    yield app_client, token
    app_client.portal.call(teardown, saved_ms, saved)


def test_cid_lookup_for_the_phone_screen(env):
    """FreePBX «CallerID Lookup» (HTTP source) asks /cid?number=… — the name and company of one person of «עובדים», the company of several
    people of one company, nothing for an unknown number; every refusal is an empty body (never «off» on a phone screen)."""
    import base64 as b64
    from app.models.company import Company
    from app.models.employee import Employee
    client, token = env
    basic = {"authorization": "Basic " + b64.b64encode(f"pbx:{token}".encode()).decode()}

    async def go():
        async with AsyncSessionLocal() as db:
            c = Company(name="CID Test Co", slug=f"{P}-cid")
            db.add(c)
            await db.flush()
            db.add_all([Employee(company_id=c.id, full_name=f"{P} Dana Cohen", mobile_phone="050-999-1101"),
                        Employee(company_id=c.id, full_name=f"{P} Twin A", work_phone="03-9991102"),
                        Employee(company_id=c.id, full_name=f"{P} Twin B", work_phone="03-9991102")])
            await db.commit()
            try:
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=0509991101", basic) == (200, f"{P} Dana Cohen - CID Test Co"[:service.CID_MAX].strip())
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=%2B972509991101", {"x-voice-token": token}) == (200, f"{P} Dana Cohen - CID Test Co"[:service.CID_MAX].strip())
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=039991102", basic) == (200, "CID Test Co")        # two people, one company
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=0521119999", basic) == (200, "")                 # unknown: the number stays
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=anonymous", basic) == (200, "")
                bad = {"authorization": "Basic " + b64.b64encode(b"pbx:wrong").decode()}
                assert await service.handle_http(PBX_IP, "GET", "//cid?number=0509991101", basic) == (200, f"{P} Dana Cohen - CID Test Co"[:service.CID_MAX].strip())  # FreePBX «//cid»
                assert await service.handle_http(PBX_IP, "GET", "/cidx?number=0509991101", basic) == (404, "")       # an unknown cid-like path: never «off» on a phone
                assert await service.handle_http(PBX_IP, "GET", "/cid?number=0509991101", bad) == (403, "")
                assert await service.handle_http("10.1.1.1", "GET", "/cid?number=0509991101", basic) == (403, "")
                assert await service.handle_http(PBX_IP, "POST", "/cid?number=0509991101", basic) == (400, "")
                assert service.basic_password({"authorization": "Basic !!!"}) is None and service.basic_password({}) is None
            finally:
                await db.execute(delete(Employee).where(Employee.company_id == c.id))
                await db.execute(delete(Company).where(Company.id == c.id))
                await db.commit()
    client.portal.call(go)


def test_route_decisions_and_result(env):
    client, token = env

    async def go():
        h = {"x-voice-token": token}
        q = f"/route?cid={NUM}&lid={P}-1&ctx=day"
        assert await service.handle_http("10.1.1.1", "GET", q, h) == (403, "off")                       # not the PBX
        assert await service.handle_http(PBX_IP, "GET", q, {"x-voice-token": "wrong"}) == (403, "off")
        assert await service.handle_http(PBX_IP, "GET", "/health", {}) == (200, "ok")
        st, uid = await service.handle_http(PBX_IP, "GET", q, h)
        assert st == 200 and len(uid) == 36
        assert (await service.handle_http(PBX_IP, "GET", f"/route?cid={NUM}&ctx=night", h))[1] == "off"     # night not enabled
        assert (await service.handle_http(PBX_IP, "GET", "/route?cid=100&ctx=day", h))[1] == "off"          # emergency
        assert (await service.handle_http(PBX_IP, "GET", f"/result?id={uid}", h))[1] == "fallback"          # not finished yet
        async with AsyncSessionLocal() as db:
            call = await store.claim(db, uid)
            assert call is not None and call.status == "active" and call.mode == "C" and call.linkedid == f"{P}-1"
            assert await store.claim(db, uid) is None                                                       # only once
            res = {"transcript": [{"role": "caller", "text": "שלום", "t": 1}], "events": [], "fields": {}, "hung_up": True, "switched": False,
                   "end_reason": "caller_hangup", "fallback_reason": "", "audio": audio.tone(500), "metrics": {"seconds": 3}}
            await store.finish(db, call, "done", res, True)
            assert await db.get(VoiceAiAudio, call.id) is not None
        assert (await service.handle_http(PBX_IP, "GET", f"/result?id={uid}", h))[1] == "done"
        # the switch off / a missing key → Shidurit at once
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.enabled = False
            await db.commit()
        assert (await service.handle_http(PBX_IP, "GET", q, h))[1] == "off"
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.enabled = True
            store.write_secret(row, "google", None)
            await db.commit()
        assert (await service.handle_http(PBX_IP, "GET", q, h))[1] == "off"
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            store.write_secret(row, "google", "AIza-test-0000")
            row.config = config.normalize({"max_calls": 1})
            await db.commit()
        first = (await service.handle_http(PBX_IP, "GET", f"/route?cid=0509990002&lid={P}-2", h))[1]
        assert len(first) == 36 and (await service.handle_http(PBX_IP, "GET", f"/route?cid=0509990003&lid={P}-3", h))[1] == "off"   # max_calls
    client.portal.call(go)


def test_journal_ai_call_is_not_missed(env):
    client, _ = env

    async def go():
        async with AsyncSessionLocal() as db:
            db.add(VoiceAiCall(call_uuid=str(uuid.uuid4()), linkedid=f"{P}-j", caller="0509990009", status="done", mode="D", ticket_status="skipped"))
            await db.commit()
            t = datetime.now(timezone.utc)
            await pbx_calls.ingest(db, {"linkedid": f"{P}-j", "direction": "in", "external_number": "0509990009", "state": "ringing", "started_at": t})
            row = await pbx_calls.ingest(db, {"linkedid": f"{P}-j", "state": "ended", "ended_at": t + timedelta(seconds=40), "disposition": "missed"})
            await db.commit()
            assert row.disposition == "ai"
            from sqlalchemy import func, select
            n = (await db.execute(select(func.count()).select_from(PbxCall).where(PbxCall.linkedid == f"{P}-j", *pbx_calls.missed_cond()))).scalar()
            assert n == 0
    client.portal.call(go)


async def _no_mail(to, subject, body, attachments=None, reply_to=None):
    return True, None


class FakePriority:
    def __init__(self, contacts=(), fail=False):
        self.contacts, self.fail, self.created, self.appended = list(contacts), fail, [], []

    def find_contacts_by_phone(self, phones):
        return list(self.contacts)

    def find_contacts(self, email):
        return []

    def create_ticket(self, payload):
        if self.fail:
            raise PriorityError("down", transient=True)
        self.created.append(payload)
        return f"SC{len(self.created):08d}"

    def find_recent_ticket(self, custname, subject, since):
        return None

    def append_text(self, docno, html):
        self.appended.append((docno, html))


def test_finalize_ticket_paths(env):
    client, _ = env
    alpha = Contact(phone_id=1, name="דני כהן", email="d@alpha.co", custname="C100", custdes="אלפא בע\"מ", phone="0509990011")

    async def make(db, n, fields=None, transcript=None):
        c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller=f"05099900{n:02d}", number_key=pbx_calls.number_key(f"05099900{n:02d}"), status="done", mode="C",
                        ticket_status="pending", fields=fields or {}, transcript=transcript or [], started_at=datetime.now(timezone.utc))
        db.add(c)
        await db.commit()
        return c.id

    async def go():
        dialog = {"caller_name": "דני", "company": "אלפא", "subject": "השרת לא עולה", "details": "השרת לא עולה", "callback_number": "0509990011",
                  "email": "", "urgent": True, "has_request": True, "from": "dialog"}
        mails = []

        async def send_mail(to, subject, body):
            mails.append((to, subject))
            return True, None
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.config = config.normalize({"ticket": {"dry_run": False}, "alerts": {"emails": ["ops@example.com"]}})
            await db.commit()
            # a dialog that called open_ticket → a real ticket, the urgent e-mail
            prio = FakePriority([alpha])
            cid = await make(db, 11, dialog)
            assert await actions.finalize(db, cid, client=prio, send_mail=send_mail) == "created"
            c = await db.get(VoiceAiCall, cid)
            assert c.ticket_no == "SC00000001" and c.contact["custname"] == "C100" and prio.created[0].contact.phone == "0509990011"
            assert len(prio.created[0].subject) <= 24 and "העוזר הקולי" in prio.created[0].html_text and mails and "דחוף" in mails[0][1]
            assert await actions.finalize(db, cid, client=prio) == "created" and len(prio.created) == 1                  # never twice
            # the same number a moment later → added to that ticket
            cid2 = await make(db, 11, dialog)
            assert await actions.finalize(db, cid2, client=prio, send_mail=send_mail) == "merged" and prio.appended[0][0] == "SC00000001"
            # a voice message: speech-to-text + Claude's extraction; an unknown number → a person decides
            cid3 = await make(db, 12)
            db.add(VoiceAiAudio(call_id=cid3, wav=audio.to_wav(audio.tone(1500)), seconds=1.5))
            await db.commit()

            async def extract(t):
                assert "המדפסת" in t
                return {"has_request": True, "caller_name": "רות", "company": "בטא", "subject": "מדפסת", "details": "המדפסת לא מדפיסה",
                        "callback_number": "", "email": "", "urgent": False}
            assert await actions.finalize(db, cid3, client=FakePriority([]), extract_fn=extract, stt=FakeStt(["המדפסת לא מדפיסה"])) == "review"
            c3 = await db.get(VoiceAiCall, cid3)
            assert c3.fields["from"] == "extract" and c3.transcript[-1]["text"] == "המדפסת לא מדפיסה" and c3.summary == "המדפסת לא מדפיסה"
            # nothing asked → no ticket
            cid4 = await make(db, 13, transcript=[{"role": "caller", "text": "אה סליחה טעות"}])

            async def nothing(t):
                return {"has_request": False, "caller_name": "", "company": "", "subject": "", "details": "", "callback_number": "", "email": "", "urgent": False}
            assert await actions.finalize(db, cid4, client=FakePriority([alpha]), extract_fn=nothing) == "skipped"
            # Priority down → failed (retried by the tick); dry run → nothing goes to Priority
            cid5 = await make(db, 14, dialog)
            assert await actions.finalize(db, cid5, client=FakePriority([alpha], fail=True), send_mail=send_mail) == "failed"
            row.config = config.normalize({"ticket": {"dry_run": True, "merge_minutes": 0}})
            await db.commit()
            prio2 = FakePriority([alpha])
            cid6 = await make(db, 15, dialog)
            assert await actions.finalize(db, cid6, client=prio2) == "dry_run" and not prio2.created
            # unknown caller with the default customer
            row.config = config.normalize({"ticket": {"dry_run": False, "unknown": "customer", "default_custname": "C999", "merge_minutes": 0}})
            await db.commit()
            prio3 = FakePriority([])
            cid7 = await make(db, 16, {**dialog, "urgent": False})
            assert await actions.finalize(db, cid7, client=prio3) == "created" and prio3.created[0].contact.custname == "C999"
    client.portal.call(go)


def test_finalize_by_email_instead_of_priority(env):
    """ticket.target = email (no Priority at all) and unknown = email (only callers Priority does not know); the address falls back to «דואר יוצא»."""
    client, _ = env
    from sqlalchemy import select
    from app.models.smtp import SmtpConfig
    alpha = Contact(phone_id=1, name="דני כהן", email="d@alpha.co", custname="C100", custdes="אלפא", phone="0509990031")
    dialog = {"caller_name": "רות", "company": "בטא", "subject": "מדפסת", "details": "המדפסת לא מדפיסה", "callback_number": "0509990031",
              "email": "ruth@beta.co", "urgent": False, "has_request": True, "from": "dialog"}

    async def make(db, n):
        c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller=f"05099900{n:02d}", number_key=pbx_calls.number_key(f"05099900{n:02d}"), status="done", mode="D",
                        ticket_status="pending", fields=dict(dialog), transcript=[{"role": "caller", "text": "המדפסת לא מדפיסה <b>"}],
                        started_at=datetime.now(timezone.utc))
        db.add(c)
        await db.commit()
        return c.id

    async def go():
        mails = []

        async def send_mail(to, subject, body, attachments=None, reply_to=None):
            mails.append({"to": to, "subject": subject, "body": body, "files": attachments or [], "reply_to": reply_to})
            return True, None

        async def broken(to, subject, body, attachments=None, reply_to=None):
            return False, "smtp down"
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            # every call by e-mail: Priority is never asked, the recording goes along, a reply goes to the caller
            row.config = config.normalize({"ticket": {"dry_run": False, "target": "email", "email_to": ["Desk@Example.com", "bad", "desk@example.com"]}})
            await db.commit()
            assert row.config["ticket"]["email_to"] == ["desk@example.com"]
            prio = FakePriority([alpha])
            cid = await make(db, 31)
            db.add(VoiceAiAudio(call_id=cid, wav=audio.to_wav(audio.tone(500)), seconds=0.5))
            await db.commit()
            assert await actions.finalize(db, cid, client=prio, send_mail=send_mail) == "emailed"
            m = mails[-1]
            assert m["to"] == ["desk@example.com"] and "מדפסת" in m["subject"] and "רות" in m["subject"] and m["reply_to"] == "ruth@beta.co"
            assert m["files"] and m["files"][0].mime_type == "audio/wav" and "&lt;b&gt;" in m["body"] and "במקום לפתוח קריאות" in m["body"]
            assert not prio.created and (await db.get(VoiceAiCall, cid)).ticket_no is None
            # dry run: nothing is sent
            row.config = config.normalize({"ticket": {"dry_run": True, "target": "email", "email_to": ["desk@example.com"]}})
            await db.commit()
            n = len(mails)
            assert await actions.finalize(db, await make(db, 32), send_mail=send_mail) == "dry_run" and len(mails) == n
            # the mail fails → failed (the tick retries)
            row.config = config.normalize({"ticket": {"dry_run": False, "target": "email", "email_to": ["desk@example.com"]}})
            await db.commit()
            assert await actions.finalize(db, await make(db, 33), send_mail=broken) == "failed"
            # Priority first; only a caller it does not know goes by e-mail — to the ticket-notification recipients of «דואר יוצא»
            row.config = config.normalize({"ticket": {"dry_run": False, "unknown": "email", "merge_minutes": 0}})
            await db.commit()
            sysc = (await db.execute(select(SmtpConfig).where(SmtpConfig.company_id.is_(None)))).scalars().first()
            created = sysc is None
            if created:
                sysc = SmtpConfig(company_id=None, host="smtp.example.com", port=587, sender_email="portal@example.com")
                db.add(sysc)
            old = sysc.recipients
            try:
                sysc.recipients = ""
                await db.commit()
                assert await actions.finalize(db, await make(db, 34), client=FakePriority([]), send_mail=send_mail) == "review"   # no address at all
                sysc.recipients = "a@example.com; b@example.com"
                await db.commit()
                cid = await make(db, 35)
                assert await actions.finalize(db, cid, client=FakePriority([]), send_mail=send_mail) == "emailed"
                assert mails[-1]["to"] == ["a@example.com", "b@example.com"] and "לא נמצא ב-Priority" in mails[-1]["body"] and not mails[-1]["files"]
                prio = FakePriority([alpha])
                assert await actions.finalize(db, await make(db, 36), client=prio, send_mail=send_mail) == "created" and prio.created   # a known caller: a ticket
            finally:
                if created:
                    await db.delete(sysc)
                else:
                    sysc.recipients = old
                await db.commit()
    client.portal.call(go)


def test_mobile_numbers_for_whatsapp():
    assert actions.is_mobile("050-123-4567") == "972501234567" and actions.is_mobile("+972 52 1234567") == "972521234567"
    assert actions.is_mobile("02-5551234") is None and actions.is_mobile("") is None


def test_api_permissions_settings_and_journal(env, monkeypatch):
    client, _ = env
    from app.tasks import voice_ai_tasks
    queued = []
    monkeypatch.setattr(voice_ai_tasks.voice_ai_finalize, "delay", lambda *a: queued.append(a))

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            heads = {}
            for n, perms in (("admin", {"voice_ai.settings": "write", "voice_ai.calls": "write"}), ("calls", {"voice_ai.calls": "read"}), ("none", {"telephony.view": "read"})):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                heads[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990021", status="done", mode="C", ticket_status="review", urgent=True,
                            fields={"caller_name": "דני", "subject": "השרת לא עולה", "from": "extract", "has_request": True},
                            transcript=[{"role": "caller", "text": "השרת לא עולה", "t": 2}])
            db.add(c)
            await db.flush()
            db.add(VoiceAiAudio(call_id=c.id, wav=audio.to_wav(audio.tone(300)), seconds=0.3))
            await db.commit()
            return heads, str(c.id)

    async def teardown():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            await db.commit()
    heads, cid = client.portal.call(setup)
    try:
        assert client.get("/api/voice-ai/settings", headers=heads["none"]).status_code == 403
        assert client.get("/api/voice-ai/settings", headers=heads["calls"]).status_code == 403
        r = client.get("/api/voice-ai/settings", headers=heads["admin"])
        body = r.json()
        assert r.status_code == 200 and body["secrets"]["anthropic"] is True and "sk-ant" not in r.text and "AIza" not in r.text
        assert "compu-voice-ai" in body["dialplan"] and body["token"]["set"] and body["token"]["hint"] not in ("", None)
        assert client.put("/api/voice-ai/settings", json={"mode": "C", "allowed_ips": ["999.1.1.1"]}, headers=heads["admin"]).status_code == 422
        ok = client.put("/api/voice-ai/settings", json={"mode": "D", "config": {"contexts": {"night": True}}, "allowed_ips": [PBX_IP]}, headers=heads["admin"])
        assert ok.status_code == 200 and ok.json()["mode"] == "D" and ok.json()["config"]["contexts"]["night"] is True
        sp = client.get("/api/voice-ai/spend", headers=heads["admin"])
        assert sp.status_code == 200 and {"credit", "today", "month", "last30", "per_call_usd"} <= set(sp.json()) and "credit" in body
        assert client.get("/api/voice-ai/spend", headers=heads["calls"]).status_code == 403
        em = client.put("/api/voice-ai/settings", json={"mode": "D", "config": {"ticket": {"target": "email", "unknown": "email", "email_to": ["x@example.com"]}},
                                                       "allowed_ips": [PBX_IP]}, headers=heads["admin"]).json()
        assert em["config"]["ticket"]["target"] == "email" and em["config"]["ticket"]["unknown"] == "email" and set(em["mail"]) == {"server", "recipients"}
        assert client.put("/api/voice-ai/secrets", json={"name": "openai", "value": "sk-x"}, headers=heads["admin"]).status_code == 422
        sec = client.put("/api/voice-ai/secrets", json={"name": "openai", "value": "sk-openai-test-123"}, headers=heads["admin"])
        assert sec.status_code == 200 and sec.json()["secrets"]["openai"] is True and "sk-openai" not in sec.text
        tok = client.post("/api/voice-ai/token", headers=heads["admin"])
        assert tok.status_code == 200 and len(tok.json()["token"]) >= 30 and tok.headers["cache-control"] == "no-store"
        assert tok.json()["token"] not in client.get("/api/voice-ai/settings", headers=heads["admin"]).text
        assert client.post("/api/voice-ai/switch", json={"enabled": False}, headers=heads["calls"]).status_code == 403
        assert client.post("/api/voice-ai/switch", json={"enabled": False}, headers=heads["admin"]).json()["enabled"] is False
        st = client.get("/api/voice-ai/status", headers=heads["calls"])
        assert st.status_code == 200 and st.json()["enabled"] is False and st.json()["mode"] == "D"
        # the journal
        lst = client.get("/api/voice-ai/calls?ticket=attention", headers=heads["calls"])
        assert lst.status_code == 200 and any(i["id"] == cid for i in lst.json()["items"])
        d = client.get(f"/api/voice-ai/calls/{cid}", headers=heads["calls"]).json()
        assert d["transcript"][0]["text"] == "השרת לא עולה" and d["audio_seconds"] == 0.3
        a = client.get(f"/api/voice-ai/calls/{cid}/audio", headers=heads["calls"])
        assert a.status_code == 200 and a.content[:4] == b"RIFF" and a.headers["cache-control"] == "no-store"
        bell = [i for i in client.get("/api/notifications", headers=heads["calls"]).json()["items"] if i["kind"] == "voice_ai" and cid in i["key"]]
        assert bell and bell[0]["severity"] == "error" and bell[0]["link"] == f"/telephony?tab=voice&call={cid}"
        assert client.post(f"/api/voice-ai/calls/{cid}/retry", headers=heads["calls"]).status_code == 403
        assert client.post(f"/api/voice-ai/calls/{cid}/retry", headers=heads["admin"]).json()["ticket_status"] == "pending" and queued
        assert client.post(f"/api/voice-ai/calls/{cid}/ack", headers=heads["admin"]).status_code == 200
        assert not [i for i in client.get("/api/notifications", headers=heads["calls"]).json()["items"] if cid in i["key"]]
        assert client.get("/api/voice-ai/calls/not-a-uuid", headers=heads["calls"]).status_code == 404
    finally:
        client.portal.call(teardown)


def test_audiosocket_wire_protocol(env, monkeypatch):
    """A fake Asterisk on a real socket: UUID → the greeting comes back → the message → «thank you» → the hang-up message; the call is «done»."""
    import struct
    client, token = env
    from app.services.voice_ai.session import Port as _Port
    from app.tasks import voice_ai_tasks
    queued = []
    monkeypatch.setattr(voice_ai_tasks.voice_ai_finalize, "delay", lambda *a: queued.append(a))
    monkeypatch.setattr(service, "build", lambda cfg, secrets, prompts=None: (FakeStt(), FakeTts(), None))
    monkeypatch.setattr(service.AudioSocketPort, "realtime", False)
    assert _Port.realtime is True

    async def go():
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.mode, row.allowed_ips = "D", ["127.0.0.1"]
            await db.commit()
        st, uid = await service.handle_http("127.0.0.1", "GET", f"/route?cid=0509990031&lid={P}-w", {"x-voice-token": token})
        assert st == 200 and len(uid) == 36
        server = await asyncio.start_server(service.on_audio, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(struct.pack(">BH", 0x01, 16) + uuid.UUID(uid).bytes)
        await writer.drain()
        got, hung, sent_message = 0, False, False
        while not hung:
            try:
                kind, payload = await asyncio.wait_for(service.read_message(reader), 0.4)
            except asyncio.TimeoutError:
                assert not sent_message, "the service went quiet after the message"
                for f in quiet_frames(0.2) + speech_frames(2.0) + quiet_frames(4.5):          # the caller speaks after the beep
                    writer.write(struct.pack(">BH", 0x10, len(f)) + f)
                await writer.drain()
                sent_message = True
                continue
            if kind == 0x10:
                got += 1
                assert len(payload) == audio.FRAME_BYTES
            elif kind == 0x00:
                hung = True
        writer.close()
        server.close()
        for _ in range(50):
            if (await service.handle_http("127.0.0.1", "GET", f"/result?id={uid}", {"x-voice-token": token}))[1] == "done":
                break
            await asyncio.sleep(0.05)
        assert (await service.handle_http("127.0.0.1", "GET", f"/result?id={uid}", {"x-voice-token": token}))[1] == "done"
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select
            call = (await db.execute(select(VoiceAiCall).where(VoiceAiCall.call_uuid == uid))).scalars().first()
            assert call.status == "done" and call.metrics["end_reason"] == "message" and await db.get(VoiceAiAudio, call.id) is not None
        assert got > 100 and queued
    client.portal.call(go)


def _sse(events: list[dict]) -> bytes:
    import json as _j
    return b"".join(f"event: {e['type']}\ndata: {_j.dumps(e, ensure_ascii=False)}\n\n".encode() for e in events)


def _stream(blocks: list[dict], stop: str) -> bytes:
    ev = [{"type": "message_start", "message": {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
                                                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 50, "output_tokens": 1}}}]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            ev.append({"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}})
            for piece in b["pieces"]:
                ev.append({"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": piece}})
        else:
            ev.append({"type": "content_block_start", "index": i, "content_block": {"type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}})
            import json as _j
            ev.append({"type": "content_block_delta", "index": i, "delta": {"type": "input_json_delta", "partial_json": _j.dumps(b["input"], ensure_ascii=False)}})
        ev.append({"type": "content_block_stop", "index": i})
    ev += [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 20}}, {"type": "message_stop"}]
    return _sse(ev)


def test_brain_dialog_through_the_sdk():
    """The real `anthropic` SDK against a fake HTTP transport: the request shape (model, effort, strict tools, the refusal fallback beta) and the
    streamed reply → sentences → open_ticket → the closing reply."""
    import json as _j
    import httpx2
    from anthropic import AsyncAnthropic
    from app.services.voice_ai import brain
    seen = []
    replies = [
        _stream([{"type": "text", "pieces": ["תודה רבה דני, ", "רשמתי. פותחת ", "עכשיו קריאה."]},
                 {"type": "tool_use", "id": "tu_1", "name": "open_ticket", "input": {"caller_name": "דני", "company": "אלפא", "problem": "מדפסת", "details": "המדפסת לא מדפיסה",
                                                                                   "callback_number": "0501234567", "email": "", "urgent": False}}], "tool_use"),
        _stream([{"type": "text", "pieces": ["הקריאה נפתחה, טכנאי יחזור אליכם. יום טוב."]},
                 {"type": "tool_use", "id": "tu_2", "name": "end_call", "input": {"reason": "done"}}], "tool_use"),
    ]

    def handler(request):
        seen.append((request.url.path, dict(request.headers), _j.loads(request.content)))
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=replies[len(seen) - 1])

    client = AsyncAnthropic(api_key="sk-test", http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)), max_retries=0)
    dlg = brain.Dialog("sk-test", "claude-opus-5-5", "low", "SYSTEM", client=client)
    said, tools = [], []

    async def on_sentence(s):
        said.append(s)

    async def on_tool(name, args):
        tools.append((name, args))
        return "נרשם"
    res = run(dlg.turn("כן, המדפסת לא מדפיסה", on_sentence, on_tool))
    assert said == ["תודה רבה דני, רשמתי.", "פותחת עכשיו קריאה.", "הקריאה נפתחה, טכנאי יחזור אליכם.", "יום טוב."]
    assert tools == [("open_ticket", {"caller_name": "דני", "company": "אלפא", "problem": "מדפסת", "details": "המדפסת לא מדפיסה", "callback_number": "0501234567",
                                      "email": "", "urgent": False})]
    assert res["end"] is True and [n for n, _ in res["tools"]] == ["open_ticket", "end_call"]
    path, headers, body = seen[0]
    assert path == "/v1/messages" and body["model"] == "claude-opus-5-5" and body["output_config"] == {"effort": "low"} and body["stream"] is True
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers.get("anthropic-beta", "")
    assert {t["name"] for t in body["tools"]} == {"open_ticket", "end_call"} and all(t["strict"] is True for t in body["tools"])
    second = seen[1][2]["messages"]
    assert second[1]["role"] == "assistant" and second[2]["content"][0]["type"] == "tool_result" and second[2]["content"][0]["tool_use_id"] == "tu_1"
    assert dlg.usage["requests"] == 2 and dlg.usage["input"] == 100


def test_brain_extract_through_the_sdk():
    import json as _j
    import httpx2
    from anthropic import AsyncAnthropic
    from app.services.voice_ai import brain
    seen = []
    fields = {"has_request": True, "caller_name": "רות", "company": "בטא", "subject": "אין אינטרנט", "details": "אין אינטרנט במשרד", "callback_number": "",
              "email": "", "urgent": True}

    def handler(request):
        seen.append(_j.loads(request.content))
        return httpx2.Response(200, json={"id": "msg_2", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": "end_turn",
                                          "stop_sequence": None, "content": [{"type": "text", "text": _j.dumps(fields, ensure_ascii=False)}],
                                          "usage": {"input_tokens": 10, "output_tokens": 10}})
    client = AsyncAnthropic(api_key="sk-test", http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)), max_retries=0)
    got = run(brain.extract("sk-test", "claude-haiku-5-5", "מדברת רות מבטא, אין אינטרנט, דחוף", "0501234567", {}, client=client))
    assert got == fields and seen[0]["output_config"]["format"]["type"] == "json_schema" and seen[0]["output_config"]["effort"] == "low"
    assert run(brain.extract("sk-test", "claude-haiku-5-5", "  ", None, {}, client=client))["has_request"] is False and len(seen) == 1


def test_brain_errors_say_why():
    """Anthropic's reason reaches the page («בדיקה»): an empty credit balance is a 400 that used to show as a bare «HTTP 400»."""
    import httpx2
    from anthropic import AsyncAnthropic
    from app.services.voice_ai import brain
    answers = [(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}}),
               (404, {"type": "error", "error": {"type": "not_found_error", "message": "model: claude-x"}}),
               (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "max_tokens: too large"}})]

    def handler(request):
        code, body = answers.pop(0)
        return httpx2.Response(code, json=body)
    client = AsyncAnthropic(api_key="sk-test", http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)), max_retries=0)
    msgs = []
    for _ in range(3):
        with pytest.raises(brain.BrainError) as e:
            run(brain.ping("sk-test", "claude-opus-5-5", client=client))
        msgs.append(str(e.value))
    assert "אין יתרה" in msgs[0] and "המודל לא זמין" in msgs[1] and msgs[2] == "Claude: HTTP 400 — max_tokens: too large"
    assert all("sk-test" not in m for m in msgs)


def test_credit_state_spend_check_route_and_alert(env):
    """No credit on the Anthropic account: marked by any request, the PBX gets «off», the bell and ONE mail; spend counted by source and model."""
    import httpx2
    from anthropic import AsyncAnthropic
    from app.services.voice_ai import brain
    from app.tasks import voice_ai_tasks
    client, _token = env
    answers = []

    def handler(request):
        code, body = answers.pop(0)
        return httpx2.Response(code, json=body)
    ok = (200, {"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn", "stop_sequence": None,
                "content": [{"type": "text", "text": "שלום"}], "usage": {"input_tokens": 1000, "output_tokens": 100}})
    empty = (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API."}})
    sdk = AsyncAnthropic(api_key="sk-test", http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)), max_retries=0)
    mails = []

    async def send_mail(to, subject, body):
        mails.append(subject)
        return True, None

    async def go():
        assert (await credit.read())["state"] == "unknown"
        async with AsyncSessionLocal() as db:
            assert await store.route(db, "0509990077", f"{P}-credit-1", "day") != "off"           # unknown credit: calls are taken
        answers.append(ok)
        await brain.ping("sk-test", "claude-opus-5-5", client=sdk)
        st = await credit.read()
        assert st["state"] == "ok" and st["checked_at"] and not credit.due(st)
        answers.append(empty)
        try:
            await brain.ping("sk-test", "claude-opus-5-5", client=sdk)
        except brain.BrainError as e:
            assert e.kind == "credit"
        st = await credit.read()
        assert st["state"] == "empty" and st["since"] and "אין יתרה" in st["message"]
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.enabled = True
            row.config = config.normalize({"alerts": {"emails": ["ops@example.com"]}})
            await db.commit()
            cfg = config.normalize(row.config)
            assert any(r["key"] == "credit" and not r["ok"] for r in store.readiness(row, cfg, st))
            assert await store.route(db, "0509990078", f"{P}-credit-2", "day") == "off"             # Shidurit, as before
            assert await credit.alert(db, cfg, send_mail) and not await credit.alert(db, cfg, send_mail) and len(mails) == 1   # one mail per outage
        # the tick's check: due while empty after 30 minutes; credit came back → «ok», the next outage mails again
        await credit._write(checked_at=(datetime.now(timezone.utc) - timedelta(minutes=31)).isoformat())
        assert credit.due(await credit.read())
        orig = brain.client_for
        brain.client_for = lambda key, timeout=25.0: sdk
        try:
            answers.append(ok)
            assert await voice_ai_tasks._credit(cfg, "sk-test", send_mail) == "ok"
            assert (await credit.read())["state"] == "ok" and (await credit.read())["alerted_at"] is None
        finally:
            brain.client_for = orig
        # the spend: 2 answered requests (the refused one costs nothing) of 1000 in / 100 out on Opus 5.5 ($4 / $20 per MTok) = 2 × $0.006
        await credit.spent("claude-haiku-5-5", 10_000, 1_000, "call")                          # + $0.0015 of a call
        async with AsyncSessionLocal() as db:
            rep = await credit.spend_report(db)
        assert rep["today"]["requests"] == 3 and rep["last30"]["requests"] == 3
        assert abs(rep["month"]["usd"] - 0.0135) < 1e-9 and rep["month"]["by_source"] == {"check": 0.012, "call": 0.0015}
        assert rep["month"]["by_model"]["claude-haiku-5-5"] == 0.0015 and rep["prices"]["claude-haiku-5-5"] == (0.10, 0.50)
    client.portal.call(go)


class FakeVapiWS:
    """Vapi's websocket: `script` = binary audio / JSON text / ("sleep", s); ends after the script, or waits for close when `wait`."""

    def __init__(self, script, wait=False):
        self.script, self.wait, self.sent, self.closed = list(script), wait, [], asyncio.Event()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        self.closed.set()

    async def send(self, m):
        self.sent.append(m)

    async def close(self):
        self.closed.set()

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for m in self.script:
            if isinstance(m, tuple):
                await asyncio.sleep(m[1])
            else:
                yield m
        if self.wait:
            await self.closed.wait()


class SlowPort(FakePort):
    """Caller frames, then silence until the far side ends (or None = hang up when `hang`); real-time playback."""
    realtime = True

    def __init__(self, frames, hang=False):
        super().__init__(list(frames))
        self.hang, self.frames_sent = hang, []

    async def read(self):
        if self.script:
            await asyncio.sleep(0.005)
            return self.script.pop(0)
        if self.hang:
            return None
        await asyncio.sleep(30)

    async def send(self, frame):
        self.frames_sent.append(frame)


def test_vapi_bridge_audio_both_ways_transcript_cost_and_fallback(monkeypatch):
    import httpx
    from app.services.voice_ai import vapi
    monkeypatch.setattr(vapi, "POLL_WAIT", 0.01)
    seen, order = [], []
    ticket = {"has_request": True, "caller_name": "דני", "company": "אלפא", "subject": "מדפסת", "details": "המדפסת לא עובדת", "callback_number": "0501234567",
              "email": "", "urgent": False}
    ended = {"id": "vc_1", "status": "ended", "endedReason": "assistant-ended-call", "cost": 0.2134,
             "costBreakdown": {"stt": 0.02, "llm": 0.05, "tts": 0.01, "vapi": 0.125, "transport": 0, "total": 0.2134, "llmPromptTokens": 9000},
             "artifact": {"messages": [{"role": "system", "message": "rules"}, {"role": "bot", "message": "שלום, הגעתם לקומפיוסנטר", "secondsFromStart": 0.4},
                                       {"role": "user", "message": "המדפסת לא עובדת", "secondsFromStart": 3.2}]}}
    polls = {"n": 0}

    def handler(request):
        seen.append((request.method, request.url.path, json.loads(request.content) if request.content else None, request.headers.get("authorization")))
        if request.method == "POST":
            return httpx.Response(201, json={"id": "vc_1", "status": "queued", "transport": {"websocketCallUrl": "wss://api.vapi.ai/vc_1/transport"}})
        order.append("get")
        polls["n"] += 1                            # the structured output comes a little after «ended»
        art = {**ended["artifact"], **({"structuredOutputs": {"so-1": {"name": "portal_ticket", "result": ticket}}} if polls["n"] >= 3 else {})}
        return httpx.Response(200, json={**ended, "artifact": art})
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cfg = config.normalize({"engine": "vapi", "vapi": {"transcriber": "deepgram", "voice": "azure"}})
    secrets = {"vapi": "vapi-private-key", "anthropic": "sk-ant-x"}
    call = {"id": "c1", "caller": "0501234567", "known": {"name": "דני", "company": "אלפא"}, "mode": "C"}
    tone = audio.tone(200)
    ws = FakeVapiWS([tone[:3200], ("sleep", 0.05), json.dumps({"type": "user-interrupted"}), ("sleep", 0.02), tone[:640],
                     json.dumps({"type": "status-update", "status": "ended", "endedReason": "assistant-ended-call"})])
    port = SlowPort([b"\x01\x00" * 160] * 5)
    orig_hangup = port.hangup

    async def hangup():
        order.append("hangup")
        await orig_hangup()
    port.hangup = hangup

    async def released(partial):                   # the service saves «done» here — before the line is released, before Vapi's report
        order.append("done")
        assert partial["fields"] == {} and partial["audio"]
    outcome, res = run(vapi.run_call(cfg, secrets, call, port, http=http, connect=lambda url: ws, on_done=released))
    assert order[:3] == ["done", "hangup", "get"] and polls["n"] == 3
    assert res["fields"] == {**ticket, "from": "vapi"} and any("Vapi מילא" in e["text"] for e in res["events"])
    assert outcome == "done" and res["transcript"] == [{"role": "assistant", "text": "שלום, הגעתם לקומפיוסנטר", "t": 0.4},
                                                       {"role": "caller", "text": "המדפסת לא עובדת", "t": 3.2}]
    body = seen[0][2]
    assert seen[0][:2] == ("POST", "/call") and seen[0][3] == "Bearer vapi-private-key" and seen[1][:2] == ("GET", "/call/vc_1")
    assert body["transport"] == {"provider": "vapi.websocket", "audioFormat": {"format": "pcm_s16le", "container": "raw", "sampleRate": 8000}}
    a = body["assistant"]
    assert a["model"]["provider"] == "anthropic" and a["model"]["model"] == "claude-sonnet-5" and a["model"]["tools"] == [{"type": "endCall", "messages": [{"type": "request-start", "content": ""}]}]
    assert "דני" in a["firstMessage"] and "open_ticket tool" in a["model"]["messages"][0]["content"] and a["serverMessages"] == []
    assert a["transcriber"] == {"provider": "deepgram", "model": "nova-3", "language": "he"} and a["voice"] == {"provider": "azure", "voiceId": "he-IL-HilaNeural", "speed": 1.0}
    assert "credentials" not in a and "server" not in a                                   # our Claude key is not sent; Vapi never calls us
    so = a["artifactPlan"]["structuredOutputs"][0]                                          # Vapi fills the ticket fields itself (billed by Vapi)
    assert so["name"] == "portal_ticket" and so["model"] == {"provider": "anthropic", "model": "claude-sonnet-5", "maxTokens": 1500}
    assert set(so["schema"]["properties"]) == set(so["schema"]["required"]) and "additionalProperties" not in so["schema"] and "0501234567" in so["description"]
    assert [m for m in ws.sent if isinstance(m, bytes)] and len([m for m in ws.sent if isinstance(m, bytes)]) == 5        # the caller's audio went up
    speech = [f for f in port.frames_sent if f != vapi.SILENCE]                             # a steady stream: silence fills the gaps
    assert res["metrics"]["interrupted"] == 1 and 2 <= len(speech) < 10 and all(len(f) == 320 for f in port.frames_sent)
    assert res["metrics"]["vapi_cost"] == 0.2134 and res["metrics"]["vapi_breakdown"]["vapi"] == 0.125 and res["end_reason"] == "assistant-ended-call"
    assert res["audio"] and "vapi-private-key" not in json.dumps(res["events"], ensure_ascii=False)
    assert vapi.ticket_fields({"artifact": {"structuredOutputs": {"x": {"name": "other", "result": {}}}}}) is None
    # our own Claude key only when the owner allows it
    cfg2 = config.normalize({"engine": "vapi", "vapi": {"byok_anthropic": True, "voice": "11labs", "voice_id": "Abc123"}})
    a2 = vapi.assistant_body(cfg2, call, secrets)
    assert a2["credentials"] == [{"provider": "anthropic", "apiKey": "sk-ant-x"}] and a2["voice"] == {"provider": "11labs", "voiceId": "Abc123", "speed": 1.0,
                                                                                                        "model": "eleven_v3", "stability": 0.5, "similarityBoost": 0.75}
    # the caller hangs up: Vapi is told to end the call
    ws3 = FakeVapiWS([], wait=True)
    outcome, res = run(vapi.run_call(cfg, secrets, call, SlowPort([b"\x01\x00" * 160] * 2, hang=True), http=http, connect=lambda url: ws3))
    assert outcome == "done" and res["hung_up"] and json.dumps({"type": "end-call"}) in ws3.sent
    polls["n"] = -100                                                                       # Vapi never gives the fields: wait a little, then without
    outcome, res = run(vapi.run_call(cfg, secrets, call, SlowPort([b"\x01\x00" * 160] * 2, hang=True), http=http, connect=lambda url: FakeVapiWS([], wait=True)))
    assert res["fields"] == {} and any("Vapi לא החזיר" in e["text"] for e in res["events"])
    # Vapi refuses the call → fallback (Shidurit), nothing heard
    bad = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "Invalid Key"})))
    outcome, res = run(vapi.run_call(cfg, secrets, call, SlowPort([]), http=bad, connect=lambda url: ws))
    assert outcome == "fallback" and res["fallback_reason"] == "Vapi: HTTP 401 — Invalid Key"
    # the key check
    assert run(vapi.ping("k", http=http))["ok"] is True
    with pytest.raises(vapi.VapiError):
        run(vapi.ping("k", http=bad))


def test_vapi_models_voices_tuning_and_clean_ending(monkeypatch):
    """Owner's test calls 2026-11-15: other models than Claude, ElevenLabs without an own Voice ID, speed / pauses / interruptions, a Latin
    company name glued to «מ» was not spoken, and a loud noise at the end (Vapi's own «goodbye» over our closing, and no audio before hang-up)."""
    import httpx
    from app.services.voice_ai import costs, vapi
    call = {"id": "c1", "caller": "0501234567", "known": {"company": "CloudApps"}, "mode": "C"}
    secrets = {"vapi": "k", "anthropic": "sk-ant-x"}
    # every model Vapi may run has a provider and a price; the structured output uses the same model, xAI falls back to OpenAI
    assert set(config.VAPI_MODELS) == set(config.VAPI_MODEL_PROVIDER) and all(m in costs.LLM for m in config.VAPI_MODELS)
    for model, provider, so_model in [("gpt-4.1-mini", "openai", ("openai", "gpt-4.1-mini")), ("gemini-3.1-flash-lite", "google", ("google", "gemini-3.1-flash-lite")),
                                      ("grok-4.20-0309-non-reasoning", "xai", config.VAPI_OUTPUT_FALLBACK)]:
        cfg = config.normalize({"engine": "vapi", "vapi": {"model": model, "byok_anthropic": True}})
        a = vapi.assistant_body(cfg, call, secrets)
        so = a["artifactPlan"]["structuredOutputs"][0]["model"]
        assert a["model"]["provider"] == provider and a["model"]["model"] == model and (so["provider"], so["model"]) == so_model
        assert "credentials" not in a                                                     # our Anthropic key never goes with another model
    assert config.normalize({"vapi": {"model": "gpt-99"}})["vapi"]["model"] == "claude-sonnet-5"
    # the tuning: clamped to Vapi's ranges, sent where Vapi reads it
    cfg = config.normalize({"engine": "vapi", "vapi": {"speed": 9, "temperature": -1, "wait_s": 0.8, "end_pause_s": 2.2, "interrupt_words": 2,
                                                       "denoise": True, "greeting_interrupt": True, "voice": "11labs", "voice_id": "matilda",
                                                       "stability": 0.3, "similarity": "x"}})
    va = cfg["vapi"]
    assert (va["speed"], va["temperature"], va["stability"], va["similarity"]) == (1.2, 0.0, 0.3, 0.75)
    a = vapi.assistant_body(cfg, call, secrets)
    assert a["voice"] == {"provider": "11labs", "voiceId": "matilda", "speed": 1.2, "model": "eleven_v3", "stability": 0.3, "similarityBoost": 0.75}
    assert a["model"]["temperature"] == 0.0 and a["firstMessageInterruptionsEnabled"] is True
    assert a["startSpeakingPlan"] == {"waitSeconds": 0.8, "transcriptionEndpointingPlan": {"onPunctuationSeconds": 0.1, "onNoPunctuationSeconds": 2.2,
                                                                                         "onNumberSeconds": 2.2}}
    assert a["stopSpeakingPlan"]["numWords"] == 2 and "כן" in a["stopSpeakingPlan"]["acknowledgementPhrases"] and "רגע" in a["stopSpeakingPlan"]["interruptionPhrases"]
    assert a["backgroundSpeechDenoisingPlan"] == {"smartDenoisingPlan": {"enabled": True}}
    assert "backgroundSpeechDenoisingPlan" not in vapi.assistant_body(config.normalize({"engine": "vapi"}), call, secrets)
    # ElevenLabs: a preset by default, an own library ID is kept; Azure: only its two Hebrew voices
    assert config.normalize({"vapi": {"voice": "11labs"}})["vapi"]["voice_id"] == "sarah"
    assert config.normalize({"vapi": {"voice": "11labs", "voice_id": "Xb7hH8MSUJpSbSDYk0k2"}})["vapi"]["voice_id"] == "Xb7hH8MSUJpSbSDYk0k2"
    assert config.normalize({"vapi": {"voice": "azure", "voice_id": "sarah"}})["vapi"]["voice_id"] == "he-IL-HilaNeural"
    # «מCloudApps» was skipped by the voice: the greeting and the model's rules separate the prefix
    assert "מ-CloudApps" in a["firstMessage"] and "מCloudApps" not in a["firstMessage"] and "«מ-CloudApps»" in a["model"]["messages"][0]["content"]
    assert config.speakable("מדברת עם Alex מCloudApps ב-2") == "מדברת עם Alex מ-CloudApps ב-2"
    # ElevenLabs reads digits in English («3334ZeroS9»): the number and the rule go in Hebrew words; Azure keeps digits
    assert config.spoken_number("+972501234567", words=True) == "אפס חמש אפס אחת שתיים שלוש ארבע חמש שש שבע"
    prompt = a["model"]["messages"][0]["content"]
    assert "אפס חמש אפס אחת" in prompt and "digit by digit in Hebrew words" in prompt and "0 5 0 1" not in prompt
    az = vapi.assistant_body(config.normalize({"engine": "vapi"}), call, secrets)["model"]["messages"][0]["content"]
    assert "0 5 0 1 2 3 4 5 6 7" in az and "Hebrew words" not in az
    assert config.digits_as_words(config.normalize({"tts": {"provider": "elevenlabs"}}))
    # the hang-up tool is silent (no Vapi «goodbye» over our closing) and the line gets silence until it is released
    assert a["model"]["tools"] == [{"type": "endCall", "messages": [{"type": "request-start", "content": ""}]}]

    def handler(request):
        if request.method == "POST":
            return httpx.Response(201, json={"id": "vc_9", "transport": {"websocketCallUrl": "wss://api.vapi.ai/vc_9/transport"}})
        return httpx.Response(200, json={"id": "vc_9", "status": "ended", "endedReason": "assistant-ended-call", "artifact": {"messages": []}})
    monkeypatch.setattr(vapi, "POLL_WAIT", 0.01)
    monkeypatch.setattr(vapi, "OUTPUT_POLLS", 1)
    port = SlowPort([b"\x01\x00" * 160] * 3)
    at_hangup = {}

    async def hangup():
        at_hangup["sent"] = list(port.frames_sent)
    port.hangup = hangup

    async def saving(partial):                     # the service writes «done» here — the caller must not hear a dead line meanwhile
        await asyncio.sleep(0.15)
    ws = FakeVapiWS([audio.tone(200)[:640], json.dumps({"type": "status-update", "status": "ended"})])
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    outcome, _ = run(vapi.run_call(cfg, secrets, call, port, http=http, connect=lambda url: ws, on_done=saving))
    sent = at_hangup["sent"]
    assert outcome == "done" and len([f for f in sent if f != vapi.SILENCE]) == 2 and sent[-1] == vapi.SILENCE and sent.count(vapi.SILENCE) >= 4
    n = len(port.frames_sent)
    run(asyncio.sleep(0.1))
    assert len(port.frames_sent) == n                                                      # and nothing after the line is released


def test_vapi_engine_readiness_and_costs(env):
    from app.services.voice_ai import costs
    client, _ = env

    async def go():
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.mode = "C"
            row.config = config.normalize({"engine": "vapi"})
            store.write_secret(row, "vapi", None)               # the server may hold a real Vapi key — the env fixture puts secrets_enc back
            await db.commit()
            keys = {r["key"]: r["ok"] for r in store.readiness(row)}
            assert keys.get("vapi") is False and "stt" not in keys and "tts" not in keys       # Vapi brings its own speech
            store.write_secret(row, "vapi", "vapi-key-0000")
            await db.commit()
            assert {r["key"]: r["ok"] for r in store.readiness(row)}["vapi"] is True
            # no Claude key and no credit at Anthropic do not stop Vapi (owner 2026-11-15)
            keys = {r["key"]: r["ok"] for r in store.readiness(row, credit_state={"state": "empty"})}
            assert "anthropic" not in keys and "credit" not in keys and all(keys.values())
            row.mode = "D"                                                                      # D always uses our pipeline
            keys = {r["key"]: r["ok"] for r in store.readiness(row, credit_state={"state": "empty"})}
            assert "stt" in keys and "anthropic" in keys
            # the ticket: Vapi's fields are used as they are — our Claude is never asked
            row.mode = "C"
            row.config = config.normalize({"engine": "vapi", "ticket": {"dry_run": True, "merge_minutes": 0}})
            anth = store.read_secrets(row).get("anthropic")
            store.write_secret(row, "anthropic", None)
            await db.commit()
            vf = {"has_request": True, "caller_name": "רות", "company": "בטא", "subject": "רשת", "details": "אין רשת", "callback_number": "0509990061",
                  "email": "", "urgent": False, "from": "vapi"}
            c1 = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990061", status="done", mode="C", ticket_status="pending", fields=vf,
                             metrics={"engine": "vapi"}, transcript=[{"role": "caller", "text": "אין רשת"}])
            c2 = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990062", status="done", mode="C", ticket_status="pending", fields={},
                             metrics={"engine": "vapi"}, transcript=[{"role": "caller", "text": "שלום"}])
            c3 = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990063", status="done", mode="C", ticket_status="pending",
                             fields={**vf, "has_request": False}, metrics={"engine": "vapi"}, transcript=[{"role": "caller", "text": "טעות"}])
            db.add_all([c1, c2, c3])
            await db.commit()

            async def never(t):
                raise AssertionError("our Claude must not be asked")
            alpha = Contact(phone_id=1, name="רות", email="", custname="C100", custdes="בטא", phone="0509990061")
            assert await actions.finalize(db, c1.id, client=FakePriority([alpha]), extract_fn=never) == "dry_run"
            assert await actions.finalize(db, c3.id, client=FakePriority([]), extract_fn=never) == "skipped"          # Vapi: no request
            assert await actions.finalize(db, c2.id, client=FakePriority([]), send_mail=_no_mail) == "review"          # no fields, no Claude key
            assert any("לטיפול ידני" in e["text"] for e in (await db.get(VoiceAiCall, c2.id)).events)
            store.write_secret(row, "anthropic", anth)
            await db.commit()
    client.portal.call(go)
    cfg = config.normalize({"engine": "vapi"})
    r = costs.report(cfg, 100, 2.0, "C")
    cur = r["current"]
    # Vapi: $0.05/min + Deepgram both channels + Azure + Claude Sonnet 5
    assert cur["vapi"] and cur["call"]["vapi"] == 0.1 and abs(cur["call"]["stt"] - 0.0048 * 2 * 2) < 1e-9 and cur["month"] == round(cur["call"]["total"] * 100, 2)
    local = next(p for p in r["presets"] if p["key"] == "cheapest")
    assert local["call"]["stt"] == 0 and local["call"]["tts"] == 0 and local["call"]["total"] < 0.01
    d = costs.report(config.normalize({}), 50, 1.0, "D")
    assert not any(p["vapi"] for p in d["presets"]) and d["current"]["call"]["tts"] == 0


def test_vapi_call_is_done_before_the_line_is_released(env, monkeypatch):
    """service.run_call with Vapi: the call is «done» (the PBX's /result) before the line is released; Vapi's report is written afterwards."""
    client, _ = env
    from app.services.voice_ai import vapi
    from app.tasks import voice_ai_tasks
    queued = []
    monkeypatch.setattr(voice_ai_tasks.voice_ai_finalize, "delay", lambda *a: queued.append(a))
    base = {"transcript": [], "events": [], "fields": {}, "hung_up": False, "switched": False, "end_reason": "", "fallback_reason": None,
            "audio": audio.tone(300), "metrics": {"engine": "vapi", "vapi_call": "vc_9"}}
    fields = {"has_request": True, "caller_name": "רות", "company": "", "subject": "רשת", "details": "אין רשת", "callback_number": "", "email": "",
              "urgent": True, "from": "vapi"}

    async def fake_run_call(cfg, secrets, info, port, on_done=None):
        await on_done(dict(base))
        async with AsyncSessionLocal() as db:
            assert await store.result(db, info["uuid"]) == "done"            # the PBX asks now → hangs up, never Shidurit
        return "done", {**base, "transcript": [{"role": "caller", "text": "אין רשת", "t": 1.0}], "fields": fields, "end_reason": "assistant-ended-call",
                        "metrics": {**base["metrics"], "vapi_cost": 0.12}}
    monkeypatch.setattr(vapi, "run_call", fake_run_call)

    async def go():
        async with AsyncSessionLocal() as db:
            c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990071", status="active", mode="C", ticket_status="pending",
                            answered_at=datetime.now(timezone.utc))
            db.add(c)
            await db.commit()
            cfg = config.normalize({"engine": "vapi"})
            assert await service.run_call(c, cfg, {}, FakePort([])) == "done"
        async with AsyncSessionLocal() as db:
            got = await db.get(VoiceAiCall, c.id)
            assert got.status == "done" and got.fields == fields and got.urgent and got.transcript[0]["text"] == "אין רשת"
            assert got.metrics["vapi_cost"] == 0.12 and got.metrics["end_reason"] == "assistant-ended-call" and got.duration_s is not None
            assert (await db.get(VoiceAiAudio, c.id)) is not None and queued == [(str(c.id),)]
    client.portal.call(go)


def test_finalize_reads_the_message_after_a_dialog_failure(env):
    """C fell back to a voice message (on_error=record): the message is only in the recording — it is transcribed even though the dialog had caller lines."""
    client, _ = env

    async def go():
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.config = config.normalize({"ticket": {"dry_run": True, "merge_minutes": 0}})
            c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990041", status="done", mode="C", ticket_status="pending",
                            metrics={"switched": True, "message": [20.0, 26.0]}, transcript=[{"role": "caller", "text": "שלום", "t": 1}])
            db.add(c)
            await db.flush()
            rec = audio.silence(20000) + audio.silence(500) + audio.tone(1000, hz=300, level=5000) + audio.silence(4500)
            db.add(VoiceAiAudio(call_id=c.id, wav=audio.to_wav(rec), seconds=audio.seconds(rec)))
            await db.commit()
            seen = []

            async def extract(t):
                seen.append(t)
                return {"has_request": True, "caller_name": "", "company": "", "subject": "רשת", "details": "אין רשת", "callback_number": "", "email": "", "urgent": False}
            got = []

            class Stt(FakeStt):
                async def transcribe(self, pcm8k, long=False):
                    got.append(audio.seconds(pcm8k))
                    return await super().transcribe(pcm8k, long)
            stt = Stt(["אין רשת במשרד"])
            assert await actions.finalize(db, c.id, client=FakePriority([]), extract_fn=extract, stt=stt) == "review"
            assert 1.0 <= got[0] <= 1.7                                     # only the message, not the 20 s before it
            assert stt.calls == 1 and "[ההקלטה] אין רשת במשרד" in seen[0] and "שלום" in seen[0]
    client.portal.call(go)



def test_finalize_d_known_caller_said_yes_the_message_is_still_transcribed(env):
    """D, a known caller answered «כן»: that answer is a caller line, but the message itself is only in the recording."""
    client, _ = env

    async def go():
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            row.config = config.normalize({"ticket": {"dry_run": True, "merge_minutes": 0}})
            c = VoiceAiCall(call_uuid=str(uuid.uuid4()), caller="0509990042", status="done", mode="D", ticket_status="pending",
                            known={"name": "אלכס", "company": "CloudApps"}, metrics={"message": [3.0, 6.0], "identity": "yes"},
                            transcript=[{"role": "assistant", "text": "האם אני מדברת עם אלכס מ-CloudApps?", "t": 0}, {"role": "caller", "text": "כן", "t": 2}])
            db.add(c)
            await db.flush()
            rec = audio.silence(3000) + audio.tone(1500, hz=300, level=5000) + audio.silence(1500)
            db.add(VoiceAiAudio(call_id=c.id, wav=audio.to_wav(rec), seconds=audio.seconds(rec)))
            await db.commit()
            seen = []

            async def extract(t):
                seen.append(t)
                return {"has_request": True, "caller_name": "אלכס", "company": "CloudApps", "subject": "מחשב", "details": "המחשב לא נדלק",
                        "callback_number": "", "email": "", "urgent": False}
            stt = FakeStt(["המחשב לא נדלק"])
            await actions.finalize(db, c.id, client=FakePriority([]), extract_fn=extract, stt=stt)
            assert stt.calls == 1 and "המחשב לא נדלק" in seen[0] and "כן" in seen[0] and "האם אני מדברת עם" in seen[0]
            assert "[ההקלטה]" not in seen[0]
    client.portal.call(go)


# ------------------------------------------------------------------ speech on our own server (local_speech) and the owner's recordings

def _fake_packs(root, keys):
    for k in keys:
        d = root / k
        for f in local_speech.PACKS[k]["files"]:
            (d / f).parent.mkdir(parents=True, exist_ok=True)
            (d / f).write_bytes(b"x")
        (d / local_speech.MARK).write_text(local_speech.PACKS[k]["revision"])


def test_local_providers_settings_and_readiness(tmp_path, monkeypatch):
    monkeypatch.setattr(local_speech, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(local_speech, "libs_ok", lambda key: True)
    cfg = config.normalize({"stt": {"provider": "local", "provider_long": "local_whisper"}, "tts": {"provider": "local", "voice": "other"}})
    assert cfg["stt"]["provider"] == "local" and cfg["stt"]["provider_long"] == "local_whisper" and cfg["tts"]["voice"] == "noa"
    assert config.normalize({"stt": {"provider": "local_whisper"}})["stt"]["provider"] == "google"          # Whisper only for recordings
    assert config.normalize({"stt": {"provider_long": "nope"}})["stt"]["provider_long"] == "same"
    assert speech.long_provider(cfg) == "local_whisper" and speech.long_provider(config.normalize({})) == "google"
    row = VoiceAiSettings(id=1, config=cfg, allowed_ips=[PBX_IP])
    store.write_secret(row, "anthropic", "sk-ant-test-0000")
    rd = {r["key"]: r for r in store.readiness(row, cfg)}
    assert not rd["stt"]["ok"] and "המודל לא הורד" in rd["stt"]["label"] and not rd["stt_long"]["ok"] and not rd["tts"]["ok"]
    _fake_packs(tmp_path, ["zipformer", "noa", "renikud"])
    rd = {r["key"]: r for r in store.readiness(row, cfg)}
    assert rd["stt"]["ok"] and rd["tts"]["ok"] and not rd["stt_long"]["ok"]                    # Whisper still missing
    _fake_packs(tmp_path, ["whisper"])
    assert all(r["ok"] for r in store.readiness(row, cfg) if r["key"] in ("stt", "stt_long", "tts"))
    (tmp_path / "noa" / local_speech.MARK).write_text("another revision")                      # an old / half download is not «installed»
    assert not local_speech.installed("noa") and local_speech.ready("tts:local")
    monkeypatch.setattr(local_speech, "libs_ok", lambda key: False)
    assert "חסרות ספריות" in local_speech.ready("stt:local")
    # no key is needed for our own speech; the prompt tells Claude to write only Hebrew letters for our voice
    assert speech.missing("stt", config.normalize({}), {}) == "google"
    sp = config.system_prompt(cfg, {}, NUM, "x")
    assert "Hebrew letters" in sp and "Hebrew letters" not in config.system_prompt(config.normalize({}), {}, NUM, "x")


def test_local_text_for_the_voice():
    t = local_speech.tts_text("בעיה ב-VPN, קריאה 12. מספר: 0 5 0")
    assert "וי פי אן" in t and "אחת שתיים" in t and "אפס חמש אפס" in t and "VPN" not in t and not any(c.isdigit() for c in t)
    assert local_speech.tts_text("G") == "ג'י"                                                                # one capital letter: its name
    # Latin words were dropped by our Hebrew voice (owner's test calls 2026-11-18): IT words, names, a prefix glued to the name
    assert local_speech.tts_text("אתם מתקשרים מ-CloudApps") == "אתם מתקשרים מקלאודאפס"
    assert local_speech.tts_text("וה-Outlook של Alex") == "והאאוטלוק של אלקס"
    assert not any("a" <= c.lower() <= "z" for c in local_speech.tts_text("Teams, Linphone, Dropbox, Smith, Office365 ו-WiFi"))
    assert local_speech.tts_text('צה"ל ו-ג\'ירפה') == 'צה"ל ו ג\'ירפה'
    assert local_speech.sentences("שלום. מה שלומך? טוב!") == ["שלום.", "מה שלומך?", "טוב!"]


class FakeEngine:
    def __init__(self):
        self.calls = []

    async def astt(self, pcm, model="fast"):
        self.calls.append(("stt", model, len(pcm)))
        return f"טקסט {model}"

    async def atts(self, text, speed=1.0):
        self.calls.append(("tts", text, speed))
        return audio.tone(100)

    def state(self):
        return {"loaded": [], "errors": {}, "counts": {}}


def test_local_clients_engine_and_port(monkeypatch):
    """In the voice service the clients use the engine itself; elsewhere (API, Celery) the 127.0.0.1 port of the service."""
    eng = FakeEngine()
    monkeypatch.setattr(local_speech, "ready", lambda need: None)
    monkeypatch.setattr(local_speech, "ENGINE", eng)
    assert run(speech.LocalStt("fast").transcribe(audio.tone(200))) == "טקסט fast"
    assert run(speech.LocalTts("noa", 1.2).synthesize("שלום")) == audio.tone(100) and eng.calls[-1] == ("tts", "שלום", 1.2)
    cfg = config.normalize({"stt": {"provider": "local", "provider_long": "local_whisper"}, "tts": {"provider": "local"}})
    assert isinstance(speech.make_stt(cfg, {}), speech.LocalStt) and speech.make_stt_long(cfg, {}).model == "whisper"
    assert isinstance(speech.make_tts(cfg, {}), speech.LocalTts)

    async def through_port():
        srv = await asyncio.start_server(service.on_local, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        monkeypatch.setattr(local_speech, "LOCAL_PORT", port)
        monkeypatch.setattr(local_speech, "ENGINE", None)                       # the client side (API / Celery) has no engine …
        monkeypatch.setattr(service.local_speech, "ENGINE", None)
        try:
            with pytest.raises(speech.SpeechError):                            # … and neither has the service yet: a clear error
                await speech.LocalStt("fast").transcribe(audio.tone(100))
            orig = service.handle_local

            async def with_engine(method, target, body):
                local_speech.ENGINE = eng                                       # the service's side of the socket
                try:
                    return await orig(method, target, body)
                finally:
                    local_speech.ENGINE = None
            monkeypatch.setattr(service, "handle_local", with_engine)
            text_ = await speech.LocalStt("whisper").transcribe(audio.tone(300), long=True)
            pcm = await speech.LocalTts("noa").synthesize("בדיקה")
            return text_, pcm
        finally:
            srv.close()
    text_, pcm = run(through_port())
    assert text_ == "טקסט whisper" and pcm == audio.tone(100) and ("stt", "whisper", 4800) in eng.calls
    st, body, _ = run(service.handle_local("GET", "/status", b""))
    assert st == 200 and b"zipformer" in body
    monkeypatch.setattr(local_speech, "ENGINE", eng)
    monkeypatch.setattr(local_speech, "ready", lambda need: "המודל לא הורד: x")
    st, body, _ = run(service.handle_local("POST", "/tts", b'{"text": "x"}'))
    assert st == 503 and "המודל לא הורד".encode() in body


def test_recorded_prompts_play_instead_of_the_synthesizer():
    cfg = config.normalize({})
    rec = {cfg["texts"]["intro"]: audio.tone(500, hz=200), cfg["texts"]["d_thanks"]: audio.tone(300, hz=250)}
    inner = FakeTts()
    tts = speech.PromptTts(inner, rec)
    port = FakePort(quiet_frames(0.5) + speech_frames(2.0) + quiet_frames(4.2) + quiet_frames(1))
    s = CallSession({"mode": "D", "caller": NUM, "known": {}}, cfg, port, FakeStt(), tts)
    assert run(s.run()) == "done"
    assert cfg["texts"]["intro"] not in inner.said and cfg["texts"]["d_thanks"] not in inner.said and tts.played == 2
    assert inner.said[:2] == [cfg["texts"]["notice"], cfg["texts"]["d_prompt"]]
    assert s.result()["transcript"][0]["text"] == config.greeting(cfg, {}, "D")                # the transcript keeps the words
    assert set(config.RECORDABLE) >= {"intro", "notice", "d_prompt", "goodbye"} and "ask_known" not in config.RECORDABLE
    assert "confirm_whatsapp" not in config.RECORDABLE
    a = audio.level(audio.silence(500) + audio.tone(400, level=1000) + audio.silence(500))
    assert max(abs(x) for x in audio.samples(a)) > 25000 and audio.seconds(audio.trim(a)) < 0.8


def test_prompts_and_local_models_api(env, monkeypatch, tmp_path):
    client, _ = env
    monkeypatch.setattr(local_speech, "MODEL_DIR", tmp_path)
    from app.tasks import voice_ai_tasks
    queued = []
    monkeypatch.setattr(voice_ai_tasks.voice_ai_models_download, "delay", lambda keys: queued.append(keys))

    async def setup():
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            saved = [(p.key, p.text, bytes(p.pcm), p.seconds, p.updated_by) for p in (await db.execute(VoiceAiPrompt.__table__.select())).all()]
            await db.execute(delete(VoiceAiPrompt))
            heads = {}
            for n, perms in (("admin", {"voice_ai.settings": "write"}), ("calls", {"voice_ai.calls": "write"})):
                g = UserGroup(name=f"{P}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{P}_{n}", email=f"{P}_{n}@example.com", full_name=n, hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                heads[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return heads, saved

    async def teardown(saved):
        from app.core.sessions import _client
        async with AsyncSessionLocal() as db:
            await db.execute(delete(VoiceAiPrompt))
            for k, t, pcm, sec, by in saved:
                db.add(VoiceAiPrompt(key=k, text=t, pcm=pcm, seconds=sec, updated_by=by))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": P + "%"})
            await db.execute(delete(User).where(User.username.like(P + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(P + "%")))
            await db.commit()
        r = _client()
        await r.delete("voice_ai:models")
        await r.aclose()

    async def current_prompts():
        async with AsyncSessionLocal() as db:
            row = await db.get(VoiceAiSettings, 1)
            return await store.prompts(db, config.normalize(row.config))
    heads, saved = client.portal.call(setup)
    try:
        wav = audio.to_wav(audio.silence(400) + audio.tone(1500, hz=300, level=3000) + audio.silence(400), 8000)
        assert client.put("/api/voice-ai/prompts/intro", files={"file": ("a.wav", wav, "audio/wav")}, headers=heads["calls"]).status_code == 403
        assert client.put("/api/voice-ai/prompts/ask_known", files={"file": ("a.wav", wav, "audio/wav")}, headers=heads["admin"]).status_code == 404
        assert client.put("/api/voice-ai/prompts/intro", files={"file": ("a.wav", b"nope", "audio/wav")}, headers=heads["admin"]).status_code == 422
        assert client.put("/api/voice-ai/prompts/intro", files={"file": ("a.wav", audio.to_wav(audio.silence(2000)), "audio/wav")},
                          headers=heads["admin"]).status_code == 422                                  # silence only
        up = client.put("/api/voice-ai/prompts/intro", files={"file": ("a.wav", wav, "audio/wav")}, headers=heads["admin"])
        assert up.status_code == 200 and up.json()["matches"] and 1.4 < up.json()["seconds"] < 1.9                # trimmed to the speech
        items = {i["key"]: i for i in client.get("/api/voice-ai/prompts", headers=heads["admin"]).json()["items"]}
        assert items["intro"]["recorded"] and not items["goodbye"]["recorded"] and "ask_known" not in items
        assert client.get("/api/voice-ai/prompts/intro/audio", headers=heads["admin"]).content[:4] == b"RIFF"
        cur = client.portal.call(current_prompts)
        assert list(cur) == [config.TEXTS["intro"]["text"]]
        # the text changes → the recording waits («לא תואם»), the synthesizer says the new text
        assert client.put("/api/voice-ai/settings", json={"mode": "C", "config": {"texts": {"intro": "שלום, קומפיוסנטר."}}, "allowed_ips": [PBX_IP]},
                          headers=heads["admin"]).status_code == 200
        items = {i["key"]: i for i in client.get("/api/voice-ai/prompts", headers=heads["admin"]).json()["items"]}
        assert items["intro"]["recorded"] and not items["intro"]["matches"] and client.portal.call(current_prompts) == {}
        assert client.delete("/api/voice-ai/prompts/intro", headers=heads["admin"]).status_code == 200
        assert client.delete("/api/voice-ai/prompts/intro", headers=heads["admin"]).status_code == 404
        # our own models
        st = client.get("/api/voice-ai/local", headers=heads["admin"])
        assert st.status_code == 200 and {p["key"] for p in st.json()["packs"]} == set(local_speech.PACKS) and not any(p["installed"] for p in st.json()["packs"])
        assert client.get("/api/voice-ai/local", headers=heads["calls"]).status_code == 403
        assert client.post("/api/voice-ai/local/download", json={"keys": ["evil/../x"]}, headers=heads["admin"]).status_code == 422
        dl = client.post("/api/voice-ai/local/download", json={"keys": ["zipformer", "noa", "renikud", "noa"]}, headers=heads["admin"])
        assert dl.status_code == 200 and queued == [["zipformer", "noa", "renikud"]]
        assert client.post("/api/voice-ai/local/download", json={"keys": ["whisper"]}, headers=heads["admin"]).status_code == 409     # one at a time
        assert client.get("/api/voice-ai/local", headers=heads["admin"]).json()["job"]["state"] == "running"
        # a model in use is not removed
        assert client.put("/api/voice-ai/settings", json={"mode": "C", "config": {"tts": {"provider": "local"}}, "allowed_ips": [PBX_IP]},
                          headers=heads["admin"]).status_code == 200
        assert client.delete("/api/voice-ai/local/noa", headers=heads["admin"]).status_code == 409
        _fake_packs(tmp_path, ["whisper"])
        assert client.delete("/api/voice-ai/local/whisper", headers=heads["admin"]).status_code == 200 and not (tmp_path / "whisper").exists()
        assert client.delete("/api/voice-ai/local/nope", headers=heads["admin"]).status_code == 404
    finally:
        client.portal.call(teardown, saved)


def test_models_download_task_and_finalize_lock(env, monkeypatch, tmp_path):
    """The Celery side: the download job writes its progress to Redis; the ticket task takes its Redis lock (it used a helper that did not exist)."""
    client, _ = env
    from app.tasks import voice_ai_tasks
    got = []

    def fake_download(keys, progress):
        for k in keys:
            got.append(k)
            progress(k, 0, 1)
            progress(k, 1, 1)
    monkeypatch.setattr(local_speech, "download", fake_download)
    assert voice_ai_tasks.voice_ai_models_download.run(["zipformer", "bad"]) == "ok" and got == ["zipformer"]

    async def state():
        from app.core.sessions import _client
        r = _client()
        raw = await r.get("voice_ai:models")
        await r.delete("voice_ai:models")
        await r.aclose()
        return raw
    import json as _json
    st = _json.loads(client.portal.call(state))
    assert st["state"] == "done" and st["done"] == ["zipformer"]

    def broken(keys, progress):
        raise OSError("disk full")
    monkeypatch.setattr(local_speech, "download", broken)
    assert voice_ai_tasks.voice_ai_models_download.run(["noa"]) == "error"
    st = _json.loads(client.portal.call(state))
    assert st["state"] == "error" and "disk full" in st["error"]
    assert client.portal.call(voice_ai_tasks._finalize, str(uuid.uuid4())) == "missing"


@pytest.mark.skipif(not all(local_speech.installed(k) and local_speech.libs_ok(k) for k in ("zipformer", "noa", "renikud")),
                    reason="the local speech models are not downloaded on this host")
def test_local_engine_real_models_round_trip():
    """The real models (no network): our voice says a sentence on the phone line, our recognizer reads it back."""
    eng = local_speech.Engine()
    pcm = eng.tts("פתחתי קריאה, וטכנאי יחזור אליכם בהקדם.")
    assert 2.0 < audio.seconds(pcm) < 8.0
    text_ = eng.stt_fast(pcm)
    assert "טכנאי" in text_ and "בהקדם" in text_


def test_dialog_steps_switches_order_own_questions_and_text_modes():
    """Owner 2026-11-15: the dialog's steps can be switched off, reordered and extended with own questions; texts carry their mode (C / D)."""
    from app.services.voice_ai import vapi
    assert set(config.TEXT_MODES) == set(config.TEXTS) and set(config.TEXT_MODES.values()) <= {"C", "D", "both"}
    assert [st["key"] for st in config.normalize({})["steps"]] == list(config.STEPS)
    # order kept, duplicates / unknown keys / empty questions dropped, «problem» always on, a missing built-in step comes back
    raw = [{"key": "summary", "on": False}, {"key": "c_anydesk", "label": "מזהה AnyDesk", "ask": "מה מספר ה-AnyDesk שלכם?"},
           {"key": "problem", "on": False, "note": "לשאול אם זה במחשב אחד או בכולם"}, {"key": "problem"}, {"key": "x_bad", "ask": "?"},
           {"key": "c_empty1", "ask": "  "}, {"key": "identity", "on": False}, {"key": "email", "on": False}]
    cfg = config.normalize({"steps": raw})
    steps = cfg["steps"]
    assert [st["key"] for st in steps] == ["summary", "c_anydesk", "problem", "identity", "email", "callback"]
    assert steps[2] == {"key": "problem", "on": True, "note": "לשאול אם זה במחשב אחד או בכולם"} and not steps[0]["on"]
    assert cfg["dialog"]["ask_email"] == "never"                                          # the e-mail step off = never ask
    many = [{"key": f"c_q{i:04d}", "ask": f"שאלה {i}"} for i in range(15)]
    assert len(config.own_steps(config.normalize({"steps": many}))) == config.MAX_OWN_STEPS
    # the prompt follows the steps: no name question, own question numbered in place, no summary → open right away
    prompt = config.system_prompt(cfg, {"company": "אלפא"}, "0501234567", "שלום")
    block = prompt.split("Steps (in this order):")[1].split("Limits that always apply")[0]
    assert "1. Do not ask for the name" in block and "2. Ask: «מה מספר ה-AnyDesk שלכם?» (for the ticket: «מזהה AnyDesk»)" in block
    assert "3. A description of the problem." in block and "The company adds: לשאול אם זה במחשב אחד או בכולם" in block
    assert "4. The callback number" in block and "E-mail" not in block and "summary" not in block
    assert "5. Call open_ticket. Put the answers to «מזהה AnyDesk» in details" in block
    assert config.greeting(cfg, {"company": "אלפא"}, "C").endswith("במה אפשר לעזור?")          # no name question in the greeting either
    # a hidden number: the callback is asked even with its step off
    off = config.normalize({"steps": [{"key": "callback", "on": False}]})
    assert "The callback number" not in config.system_prompt(off, {}, "0501234567", "") and "The callback number" in config.system_prompt(off, {}, None, "")
    # the default steps read as before
    d = config.system_prompt(config.normalize({}), {}, "0501234567", "").split("Steps (in this order):")[1]
    assert "1. Name and company." in d and "5. Say a one-sentence summary" in d and "6. When they confirm, call open_ticket." in d
    # the answers reach the ticket: our Claude's rules and Vapi's structured output
    assert "«מזהה AnyDesk»" in config.extract_rules(cfg) and config.extract_rules(config.normalize({})) == config.EXTRACT_RULES
    call = {"id": "c1", "caller": "0501234567", "known": {}, "mode": "C"}
    vcfg = config.normalize({"engine": "vapi", "steps": raw})
    a = vapi.assistant_body(vcfg, call, {"vapi": "k"})
    assert "«מזהה AnyDesk»" in a["artifactPlan"]["structuredOutputs"][0]["description"] and "in the last step, instead of calling open_ticket" in a["model"]["messages"][0]["content"]


def test_pronounce_dictionary_and_name_hints():
    """Owner 2026-11-18: «מילון הגייה» for every voice, and the company's names as a hint against misheard names."""
    from app.services.voice_ai import speech
    cfg = config.normalize({"pronounce": [{"from": "CloudApps", "to": "קלאוד אפס"}, {"from": "cloudapps", "to": "x"}, {"from": "", "to": "y"},
                                          {"from": "Compucenter", "to": "קומפיוסנטר"}]})
    assert cfg["pronounce"] == [{"from": "CloudApps", "to": "קלאוד אפס"}, {"from": "Compucenter", "to": "קומפיוסנטר"}]
    fake = speech.FakeTts()
    tts = speech.Pronounce(fake, cfg["pronounce"])
    assert tts.apply("שלום מ-cloudapps ומ-CloudAppsX") == "שלום מ-קלאוד אפס ומ-CloudAppsX"            # whole words, any case
    run(tts.synthesize("CloudApps"))
    assert fake.said[-1] == "קלאוד אפס"
    assert speech.tts_key(cfg) != speech.tts_key(config.normalize({}))                              # a changed dictionary = new audio
    assert isinstance(speech.make_tts(config.normalize({"tts": {"provider": "local"}, "pronounce": cfg["pronounce"]}), {}), speech.Pronounce)
    p = config.system_prompt(config.normalize({}), {"company": "אלפא"}, "0501234567", "", names=["יבגני כהן", "אלכס לוי"])
    assert "«יבגני כהן», «אלכס לוי»" in p and "Never say a name from this list" in p and "repeat it once" in p
    assert "People of the company" not in config.system_prompt(config.normalize({}), {}, "0501234567", "")

