"""
The release e-mail (services/release_mail.py): every notes file is complete, the CURRENT version has one (a release
without notes fails here), the e-mail is rendered RTL and escaped, it goes out once per version, and the settings API
needs system.smtp. Mail goes through a fake; the settings row's release_mail is restored.
"""
import json
import re

import pytest
from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.system_settings import SystemSettings
from app.services import release_mail as rm
from app.version import VERSION

KEYS = {"features", "improvements", "fixes", "security"}


@pytest.mark.parametrize("version", rm.versions())
def test_notes_are_complete(version):
    n = rm.load(version)
    assert n and n["version"] == version and re.match(r"^\d{4}-\d{2}-\d{2}$", n["date"])
    assert len(n["title"]) >= 10 and len(n["summary"]) >= 60
    assert re.search(r"[֐-׿]", n["title"] + n["summary"])            # Hebrew
    assert set(n["sections"]) <= KEYS and any(n["sections"].values())
    for items in n["sections"].values():
        for it in items:
            assert it["title"].strip() and re.search(r"[֐-׿]", it["title"] + it.get("text", ""))
    for h in n.get("highlights") or []:
        assert h["title"] and h["text"]
    assert all(isinstance(a, str) and a for a in n.get("admin") or [])


def test_current_version_has_notes():
    """CLAUDE.md «Releases»: every release adds app/release_notes/<version>.json."""
    assert rm.load(VERSION), f"no release notes for {VERSION}"


def test_render_is_rtl_and_escaped():
    n = {"version": "9.9.9", "date": "2026-10-13", "title": "כותרת <b>", "summary": "תקציר " * 20,
         "highlights": [{"icon": "✨", "title": "א", "text": "<script>x</script>"}],
         "sections": {"features": [{"title": "חדש", "text": "טקסט", "area": "מודול"}], "security": [{"title": "אבטחה", "text": "x"}]},
         "admin": ["לעשות"]}
    subject, html = rm.render(n, "https://portal.example.com")
    assert subject.startswith("פורטל השירות CloudApps — גרסה 9.9.9")
    assert 'dir="rtl"' in html and "<script>" not in html and "&lt;script&gt;" in html and "כותרת &lt;b&gt;" in html
    assert "חדש בגרסה" in html and "אבטחה" in html and "תקלות שתוקנו" not in html          # empty sections are left out
    assert "https://portal.example.com" in html and "לתשומת לב מנהלי המערכת" in html


def test_sent_once_per_version_and_api(app_client, monkeypatch):
    from app.core import security
    from app.core.permissions import normalize_permissions
    from app.models.user import User
    from app.models.user_group import UserGroup
    from app.services import domain_email_service as des
    from sqlalchemy import delete
    client = app_client
    sent = []

    async def fake_send(p, to, subject, body, *a, **k):
        sent.append((tuple(to), subject))
        return True, None

    async def fake_smtp(db):
        return object()
    monkeypatch.setattr(des, "send_html", fake_send)
    monkeypatch.setattr(des, "resolve_any_smtp", fake_smtp)

    async def setup():
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            keep = dict(row.release_mail or {})
            row.release_mail = {"enabled": True, "recipients": "boss@example.com, team@example.com"}
            g = UserGroup(name="rbactest_rm_g", permissions=normalize_permissions({"system.smtp": "write"}))
            r = UserGroup(name="rbactest_rm_r", permissions=normalize_permissions({}))
            db.add_all([g, r])
            await db.flush()
            u = User(username="rbactest_rm_w", email="w@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            n = User(username="rbactest_rm_n", email="n@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=r.id)
            db.add_all([u, n])
            await db.commit()
            return keep, security.create_user_token(u), security.create_user_token(n)

    async def cleanup(keep):
        async with AsyncSessionLocal() as db:
            row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            row.release_mail = keep
            await db.execute(delete(User).where(User.username.like("rbactest_rm_%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like("rbactest_rm_%")))
            await db.commit()

    async def tick():
        async with AsyncSessionLocal() as db:
            return await rm.tick(db)
    keep, tw, tn = client.portal.call(setup)
    try:
        res = client.portal.call(tick)
        assert res["ok"] and sent == [(("boss@example.com", "team@example.com"), sent[0][1])] and VERSION in sent[0][1]
        assert client.portal.call(tick) == {"skipped": "already sent"} and len(sent) == 1          # once per version
        h = {"Authorization": f"Bearer {tw}"}
        assert client.get("/api/system/release-mail", headers={"Authorization": f"Bearer {tn}"}).status_code == 403
        d = client.get("/api/system/release-mail", headers=h).json()
        assert d["last_version"] == VERSION and d["current"] == VERSION and d["has_notes"] and d["versions"][0]["version"]
        pv = client.get(f"/api/system/release-mail/preview/{VERSION}", headers=h)
        assert pv.status_code == 200 and 'dir="rtl"' in pv.text
        # a test to me is not «the» release mail
        r = client.post("/api/system/release-mail/send", headers=h, json={"version": VERSION, "to": ["me@example.com"]})
        assert r.status_code == 200 and sent[-1][0] == ("me@example.com",) and r.json()["history"][0]["test"] is True
        assert client.put("/api/system/release-mail", headers=h, json={"enabled": False, "recipients": "bad address"}).status_code == 422
        assert client.put("/api/system/release-mail", headers=h, json={"enabled": False, "recipients": ""}).json()["settings"]["enabled"] is False

        async def reset():
            async with AsyncSessionLocal() as db:
                row = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
                row.release_mail = {**row.release_mail, "last_version": None}
                await db.commit()
        client.portal.call(reset)
        assert client.portal.call(tick) == {"skipped": "off"}
    finally:
        client.portal.call(cleanup, keep)
