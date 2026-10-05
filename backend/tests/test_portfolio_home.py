"""
«דף הבית» of a company (services/portfolio_home.py, routers/portfolio_home.py, docs/PORTFOLIO_HOME.md):
v1 → v2, field types, caps, templates; the page API with its per-permission parts.
Temporary users / groups / companies: phtest*. The system template is restored after the module.
"""
import pytest
from sqlalchemy import delete, select, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.models.user_group import UserGroup
from app.services import portfolio_home as ph

PREFIX = "phtest"


# ---------- normalize ----------

def test_v1_is_converted_with_guessed_types():
    v1 = {"general": [{"label": "טלפון", "value": "026721785"}, {"label": "אימייל מרכזי", "value": "a@b.co"},
                      {"label": "כתובת IP", "value": "1.2.3.4"}, {"label": "אתר", "value": "https://x.co"}, {"label": "", "value": ""}],
          "services_location": [], "used_services": [{"label": "Acronis", "value": "כן"}]}
    d = ph.normalize(v1)
    assert d["version"] == 2 and [s["title"] for s in d["sections"]] == ["מידע כללי", "שירותים בשימוש"]
    assert [f["type"] for f in d["sections"][0]["fields"]] == ["phone", "email", "ip", "url"]   # the empty row is dropped
    assert d["sections"][0]["fields"][0]["value"] == "026721785"
    assert d["widgets"] == ph.WIDGETS


def test_junk_is_dropped_and_capped():
    d = ph.normalize({"version": 2, "evil": 1, "tags": ["a", "a", {"x": 1}, "b" * 99], "about": "x" * 9000,
                      "sections": [{"id": "s1", "title": "T", "kind": "nope", "width": "huge", "fields": [{"label": "L", "value": "v", "type": "script"}]},
                                   {"id": "s1", "kind": "contacts", "contacts": [{"name": "דנה", "phone": "050"}, {"x": 1}]},
                                   {"kind": "text", "text": "שלום"}, "junk"] + [{"title": str(i)} for i in range(40)],
                      "widgets": {"notes": False, "unknown": True}})
    assert "evil" not in d and d["tags"] == ["a", "b" * 40] and len(d["about"]) == ph.LONG
    s = d["sections"]
    assert len(s) == ph.MAX_SECTIONS
    assert s[0]["kind"] == "fields" and s[0]["width"] == "third" and s[0]["fields"][0]["type"] == "text"
    assert s[1]["id"] != "s1" and s[1]["contacts"] == [{"id": s[1]["contacts"][0]["id"], "name": "דנה", "role": "", "phone": "050", "email": "", "note": ""}]
    assert s[2]["text"] == "שלום" and s[3]["title"] == "0"
    assert d["widgets"] == {**ph.WIDGETS, "notes": False}


def test_templates_clear_values_and_get_fresh_ids():
    page = ph.normalize({"version": 2, "about": "סוד", "sections": [
        {"id": "a1", "title": "רשת", "fields": [{"id": "f1", "label": "IP", "value": "1.2.3.4", "type": "ip"}]},
        {"id": "a2", "title": "אנשי קשר", "kind": "contacts", "contacts": [{"name": "דנה"}]}]})
    t = ph.as_template(page)
    assert t["about"] == "" and t["sections"][0]["fields"][0] == {"id": "f1", "label": "IP", "value": "", "type": "ip"}
    assert t["sections"][1]["contacts"] == []
    new = ph.from_template(t)
    assert new["sections"][0]["id"] != "a1" and new["sections"][0]["fields"][0]["id"] != "f1"
    assert ph.from_template(None)["sections"][0]["title"] == "מידע כללי"
    assert ph.is_empty({}) and ph.is_empty(None) and not ph.is_empty({"general": [{"label": "x"}]})


# ---------- API ----------

@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(Company.__table__.update().where(Company.name.like(PREFIX + "%")).values(parent_id=None))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            saved = s.portfolio_home_template if s else None
            if s:
                s.portfolio_home_template = None
            parent = Company(name=PREFIX + " אם", slug=PREFIX + "-p")
            db.add(parent)
            await db.flush()
            child = Company(name=PREFIX + " בת", slug=PREFIX + "-c", parent_id=parent.id,
                            portfolio_data={"general": [{"label": "טלפון", "value": "03-1234567"}]})
            db.add(child)
            groups = {"admin": {"companies": "write", "portfolio.home": "write", "portfolio.notes": "write"},
                      "editor": {"portfolio.home": "write"}, "notes": {"portfolio.notes": "read"}, "none": {"tickets.submit": "write"}}
            tokens = {}
            for n, perms in groups.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                         hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return tokens, str(parent.id), str(child.id), saved

    async def restore(saved):
        async with AsyncSessionLocal() as db:
            s = (await db.execute(select(SystemSettings).order_by(SystemSettings.id).limit(1))).scalars().first()
            if s:
                s.portfolio_home_template = saved
                await db.commit()

    try:
        app_client.portal.call(cleanup)
        tokens, parent, child, saved = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens, parent, child
    app_client.portal.call(cleanup)
    app_client.portal.call(restore, saved)


def test_page_parts_follow_permissions(ctx):
    client, h, parent, child = ctx
    r = client.get(f"/api/portfolio-home/{child}", headers=h["editor"])
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["company"]["parent"]["name"] == PREFIX + " אם" and p["from_template"] is False
    assert p["data"]["sections"][0]["fields"][0] == {**p["data"]["sections"][0]["fields"][0], "type": "phone", "value": "03-1234567"}
    assert "notes" not in p["stats"] and p["kb"] is None and p["acronis"] is None
    # notes-only user: the page opens, without the company data
    p = client.get(f"/api/portfolio-home/{child}", headers=h["notes"]).json()
    assert p["data"] is None and p["stats"]["notes"] == 0
    assert client.get(f"/api/portfolio-home/{child}", headers=h["none"]).status_code == 403
    # a company without a page gets the template; the parent lists its children
    p = client.get(f"/api/portfolio-home/{parent}", headers=h["admin"]).json()
    assert p["from_template"] is True and p["data"]["sections"][0]["title"] == "מידע כללי"
    assert [c["name"] for c in p["company"]["children"]] == [PREFIX + " בת"]


def test_save_page_and_template(ctx):
    client, h, parent, child = ctx
    data = {"version": 2, "about": "גן ילדים", "sections": [{"title": "רשת", "fields": [{"label": "IP", "value": "8.8.8.8", "type": "ip"}]}]}
    assert client.put(f"/api/portfolio-home/{child}", headers=h["notes"], json={"data": data}).status_code == 403
    r = client.put(f"/api/portfolio-home/{child}", headers=h["editor"], json={"data": data})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/portfolio-home/{child}", headers=h["editor"]).json()["data"]["about"] == "גן ילדים"
    # the old PUT /companies path normalizes too
    r = client.put(f"/api/companies/{child}", headers=h["editor"], json={"portfolio_data": {"general": [{"label": "פקס", "value": "1"}]}})
    assert r.status_code == 200 and r.json()["portfolio_data"]["sections"][0]["fields"][0]["type"] == "phone"
    # template: only companies:write; values never get into it
    assert client.put("/api/portfolio-home/template", headers=h["editor"], json={"template": data}).status_code == 403
    r = client.put("/api/portfolio-home/template", headers=h["admin"], json={"template": data})
    assert r.status_code == 200 and r.json()["custom"] is True
    assert r.json()["template"]["sections"][0]["fields"][0]["value"] == "" and r.json()["template"]["about"] == ""
    assert client.get(f"/api/portfolio-home/{parent}", headers=h["admin"]).json()["data"]["sections"][0]["title"] == "רשת"
    r = client.put("/api/portfolio-home/template", headers=h["admin"], json={"template": None})
    assert r.json()["custom"] is False
