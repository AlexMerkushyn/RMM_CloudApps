"""
The bell next to the profile (services/notifications.py, owner 2026-10-17): a FortiGate silent for more than a day is an
item that opens its company — only for users who may open it; modules in warn / error only for system.modules.
Companies / users «ntftest…», FortiGate serials FGTNTF*.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.firewall import FwDevice
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "ntftest"


@pytest.fixture(scope="module")
def ctx(app_client):
    async def cleanup():
        async with AsyncSessionLocal() as db:
            await db.execute(delete(FwDevice).where(FwDevice.serial.like("FGTNTF%")))
            await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
            await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
            await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
            await db.commit()

    async def setup():
        async with AsyncSessionLocal() as db:
            c = Company(name=PREFIX + " co", slug=PREFIX + "-co")
            db.add(c)
            await db.flush()
            now = datetime.now(timezone.utc)
            db.add(FwDevice(company_id=c.id, serial="FGTNTF0000001", hostname="ntf-old", last_status_at=now - timedelta(days=4)))
            db.add(FwDevice(company_id=c.id, serial="FGTNTF0000002", hostname="ntf-fresh", last_status_at=now - timedelta(hours=2)))
            tokens = {}
            for n, perms in {"fw": {"firewall.view": "read"}, "tab": {"portfolio.firewall": "read"}, "mods": {"system.modules": "write"},
                             "none": {"tickets.submit": "write"}}.items():
                g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
                db.add(g)
                await db.flush()
                u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
                db.add(u)
                await db.flush()
                tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
            await db.commit()
            return str(c.id), tokens
    try:
        app_client.portal.call(cleanup)
        cid, tokens = app_client.portal.call(setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, cid, tokens
    app_client.portal.call(cleanup)


def test_bell_items_follow_permissions(ctx):
    client, cid, h = ctx
    assert client.get("/api/notifications").status_code == 401
    mine = lambda items: [i for i in items if i["kind"] == "firewall" and "ntf-" in i["title"]]  # noqa: E731
    fw = client.get("/api/notifications", headers=h["fw"]).json()["items"]
    got = mine(fw)
    assert len(got) == 1 and "ntf-old" in got[0]["title"] and got[0]["link"] == f"/firewall/companies/{cid}"
    assert got[0]["severity"] == "error" and "4 ימים" in got[0]["text"] and PREFIX in got[0]["text"]
    assert not [i for i in fw if i["kind"] == "module"]                       # modules: only with system.modules
    tab = mine(client.get("/api/notifications", headers=h["tab"]).json()["items"])
    assert tab[0]["link"] == f"/portfolio/{cid}/firewall"                     # the company tab for portfolio.firewall
    assert client.get("/api/notifications", headers=h["none"]).json()["items"] == []
    mods = client.get("/api/notifications", headers=h["mods"]).json()["items"]
    assert all(i["kind"] == "module" and i["link"].startswith("/admin/modules/") and i["severity"] in ("warn", "error") for i in mods)
