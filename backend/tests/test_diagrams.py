"""
Diagram module (draw.io): conversion of old React Flow diagrams, XML validation, and the API
(optimistic concurrency, version snapshots, previews, permissions). API tests run the app
in-process against the configured database with a temporary company/users named rbactest_dg*.
"""
import pytest
from defusedxml import ElementTree as SafeET
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.company import Company
from app.models.knowledge_article import KnowledgeArticle
from app.models.user import User
from app.models.user_group import UserGroup
from app.utils.diagram_convert import (
    EMPTY_XML, InvalidDiagram, reactflow_to_mxfile, validate_preview, validate_xml,
)
from app.utils.diagram_shapes import SHAPES, library_entries

# --- conversion / validation (no database) ------------------------------------------------------

LEGACY_NODES = [
    {"id": "g", "type": "group", "position": {"x": 0, "y": 0}, "style": {"width": 400, "height": 300},
     "data": {"label": "VLAN 10", "color": "#1976d2"}},
    {"id": "a", "type": "infrastructure", "position": {"x": 20, "y": 40},
     "data": {"label": "FW <main>", "iconKey": "firewall", "ip": "10.0.0.1", "vlan": "10", "vlanColor": "#ff0000",
              "description": "edge \"firewall\""}},
    {"id": "b", "type": "infrastructure", "position": {"x": 200, "y": 40},
     "data": {"label": "note", "iconKey": "note", "color": "#fff9c4"}},
    {"id": "c", "type": "infrastructure", "position": {"x": 300, "y": 40}, "data": {"label": "?", "iconKey": "unknown"}},
]
LEGACY_EDGES = [
    {"id": "e1", "source": "a", "target": "b", "sourceHandle": "right", "targetHandle": "left",
     "style": {"stroke": "#90a4ae", "strokeWidth": 2}},
    {"id": "e2", "source": "a", "target": "missing"},
]


def test_convert_legacy_diagram():
    xml = reactflow_to_mxfile(LEGACY_NODES, LEGACY_EDGES, "רשת")
    root = SafeET.fromstring(validate_xml(xml))
    objects = root.findall(".//object")
    assert len(objects) == 4
    fw = next(o for o in objects if o.get("device_type") == "firewall")
    assert fw.get("ip") == "10.0.0.1" and fw.get("vlan") == "10" and fw.get("tooltip") == 'edge "firewall"'
    assert "FW &lt;main&gt;" in fw.get("label")          # label stays escaped HTML
    assert "strokeColor=#ff0000" in fw.find("mxCell").get("style")
    zone = next(o for o in objects if o.get("device_type") == "zone")
    assert zone.find("mxCell/mxGeometry").get("width") == "400"
    assert "container=1" in zone.find("mxCell").get("style")
    assert objects[0] is zone                            # groups drawn first (behind)
    unknown = next(o for o in objects if o.get("label") == "?")
    assert unknown.get("device_type") == "server"        # fallback
    edges = root.findall(".//mxCell[@edge='1']")
    assert len(edges) == 1                               # dangling edge dropped
    assert "exitX=1" in edges[0].get("style") and "entryX=0" in edges[0].get("style")


def test_convert_empty_and_library():
    validate_xml(reactflow_to_mxfile([], [], "x"))
    validate_xml(EMPTY_XML)
    entries = library_entries()
    assert len(entries) == len(SHAPES)
    for e in entries:
        SafeET.fromstring(e["xml"])
        assert e["w"] > 0 and e["h"] > 0 and e["title"]


@pytest.mark.parametrize("bad", [
    "", "not xml", "<svg/>",
    '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><mxfile>&a;</mxfile>',
    "<mxfile>" + "x" * (11 * 1024 * 1024) + "</mxfile>",
])
def test_validate_xml_rejects(bad):
    with pytest.raises(InvalidDiagram):
        validate_xml(bad)


def test_validate_preview():
    validate_preview('<svg xmlns="http://www.w3.org/2000/svg"/>')
    validate_preview('<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"/>')
    with pytest.raises(InvalidDiagram):
        validate_preview("<html><script>alert(1)</script></html>")


# --- API ----------------------------------------------------------------------------------------

PREFIX = "rbactest_dg"


async def _setup():
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT 1"))
        company = Company(name=PREFIX, slug=PREFIX)
        writer_g = UserGroup(name=PREFIX + "_w", permissions=normalize_permissions({"portfolio.diagram": "write", "portfolio.kb": "write"}))
        reader_g = UserGroup(name=PREFIX + "_r", permissions=normalize_permissions({"portfolio.diagram": "read", "portfolio.kb": "read"}))
        db.add_all([company, writer_g, reader_g])
        await db.flush()
        users = {}
        for name, g in (("w", writer_g), ("w2", writer_g), ("r", reader_g)):
            u = User(username=f"{PREFIX}_{name}", email=f"{PREFIX}_{name}@example.com",
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            users[name] = u
        await db.commit()
        return str(company.id), {k: security.create_user_token(u) for k, u in users.items()}


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Company).where(Company.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    client = app_client
    try:
        client.portal.call(_cleanup)
        company, tokens = client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield client, company, {k: {"Authorization": f"Bearer {t}"} for k, t in tokens.items()}
    client.portal.call(_cleanup)


def _doc(label: str) -> str:
    return EMPTY_XML.replace('<mxCell id="1" parent="0"/>',
                             f'<mxCell id="1" parent="0"/><mxCell id="t" value="{label}" vertex="1" parent="1">'
                             f'<mxGeometry width="80" height="20" as="geometry"/></mxCell>')


def test_diagram_lifecycle(ctx):
    client, company, h = ctx
    # create (invalid import rejected, empty diagram by default)
    assert client.post("/api/infra-diagrams/", json={"name": "x", "company_id": company, "xml": "<html/>"}, headers=h["w"]).status_code == 422
    r = client.post("/api/infra-diagrams/", json={"name": "רשת", "company_id": company}, headers=h["w"])
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["version"] == 1 and "<mxfile" in d["xml"] and d["has_preview"] is False
    did = d["id"]

    # content save needs base_version; stale version -> 409 with who saved
    assert client.put(f"/api/infra-diagrams/{did}", json={"xml": _doc("a")}, headers=h["w"]).status_code == 422
    r = client.put(f"/api/infra-diagrams/{did}", json={"xml": _doc("a"), "base_version": 1}, headers=h["w"])
    assert r.status_code == 200 and r.json()["version"] == 2
    r = client.put(f"/api/infra-diagrams/{did}", json={"xml": _doc("b"), "base_version": 1}, headers=h["w2"])
    assert r.status_code == 409
    assert r.json()["detail"]["version"] == 2 and r.json()["detail"]["updated_by"]

    # a different user saving right after creates a snapshot; same user within 10 min does not
    r = client.put(f"/api/infra-diagrams/{did}", json={"xml": _doc("b"), "base_version": 2}, headers=h["w2"])
    assert r.json()["version"] == 3
    r = client.put(f"/api/infra-diagrams/{did}", json={"xml": _doc("c"), "base_version": 3}, headers=h["w2"])
    assert r.json()["version"] == 4
    versions = client.get(f"/api/infra-diagrams/{did}/versions", headers=h["r"]).json()
    assert [v["version"] for v in versions] == [2, 1]

    # restore keeps the current content as a version too
    v1 = next(v for v in versions if v["version"] == 1)
    assert client.get(f"/api/infra-diagrams/{did}/versions/{v1['id']}", headers=h["r"]).json()["xml"] == d["xml"]
    r = client.post(f"/api/infra-diagrams/{did}/versions/{v1['id']}/restore", headers=h["w"])
    assert r.status_code == 200 and r.json()["version"] == 5
    assert client.get(f"/api/infra-diagrams/{did}", headers=h["r"]).json()["xml"] == d["xml"]
    assert len(client.get(f"/api/infra-diagrams/{did}/versions", headers=h["r"]).json()) == 3

    # preview: SVG only, served inert
    assert client.put(f"/api/infra-diagrams/{did}", json={"preview_svg": "<html/>"}, headers=h["w"]).status_code == 422
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>ok</text></svg>'
    before = client.get(f"/api/infra-diagrams/{did}", headers=h["r"]).json()["updated_at"]
    assert client.put(f"/api/infra-diagrams/{did}", json={"preview_svg": svg}, headers=h["w"]).status_code == 200
    assert client.get(f"/api/infra-diagrams/{did}", headers=h["r"]).json()["updated_at"] == before
    r = client.get(f"/api/infra-diagrams/{did}/preview.svg", headers=h["r"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert "default-src 'none'" in r.headers["content-security-policy"]
    listing = client.get(f"/api/infra-diagrams/company/{company}", headers=h["r"]).json()
    assert listing[0]["has_preview"] is True and listing[0]["version"] == 5

    # rename without content, duplicate, delete
    assert client.put(f"/api/infra-diagrams/{did}", json={"name": "חדש"}, headers=h["w"]).json()["version"] == 5
    dup = client.post(f"/api/infra-diagrams/{did}/duplicate", headers=h["w"])
    assert dup.status_code == 201 and dup.json()["name"] == "חדש (עותק)"
    assert client.delete(f"/api/infra-diagrams/{did}", headers=h["w"]).status_code == 204
    assert client.get(f"/api/infra-diagrams/{did}", headers=h["r"]).status_code == 404


def test_diagram_permissions(ctx):
    client, company, h = ctx
    did = client.post("/api/infra-diagrams/", json={"name": "p", "company_id": company}, headers=h["w"]).json()["id"]
    assert client.get(f"/api/infra-diagrams/{did}", headers=h["r"]).status_code == 200
    assert client.get("/api/infra-diagrams/library", headers=h["r"]).json()["entries"]
    assert client.put(f"/api/infra-diagrams/{did}", json={"name": "z"}, headers=h["r"]).status_code == 403
    assert client.delete(f"/api/infra-diagrams/{did}", headers=h["r"]).status_code == 403
    assert client.post("/api/infra-diagrams/", json={"name": "q", "company_id": company}, headers=h["r"]).status_code == 403
    assert client.post("/api/infra-diagrams/", json={"name": "q", "company_id": "00000000-0000-0000-0000-000000000000"},
                       headers=h["w"]).status_code == 404


async def _make_article(company_id: str, title: str) -> str:
    async with AsyncSessionLocal() as db:
        a = KnowledgeArticle(company_id=company_id, title=title, content="<p>x</p>")
        db.add(a)
        await db.commit()
        return str(a.id)


async def _make_company(name: str) -> str:
    async with AsyncSessionLocal() as db:
        c = Company(name=name, slug=name)
        db.add(c)
        await db.commit()
        return str(c.id)


async def _delete_article(article_id: str):
    async with AsyncSessionLocal() as db:
        await db.execute(delete(KnowledgeArticle).where(KnowledgeArticle.id == article_id))
        await db.commit()


def test_article_diagram_links(ctx):
    client, company, h = ctx
    did = client.post("/api/infra-diagrams/", json={"name": "מקושרת", "company_id": company}, headers=h["w"]).json()["id"]
    art = client.portal.call(_make_article, company, "מאמר רשת")

    r = client.post(f"/api/infra-diagrams/{did}/articles", json={"article_id": art}, headers=h["w"])
    assert r.status_code == 201 and [a["title"] for a in r.json()] == ["מאמר רשת"]
    # idempotent
    assert len(client.post(f"/api/infra-diagrams/{did}/articles", json={"article_id": art}, headers=h["w"]).json()) == 1
    linked = client.get(f"/api/infra-diagrams/by-article/{art}", headers=h["r"]).json()
    assert [d["name"] for d in linked] == ["מקושרת"]
    assert client.get(f"/api/infra-diagrams/{did}/articles", headers=h["r"]).json()[0]["id"] == art

    # readers cannot link; articles of another company cannot be linked
    assert client.post(f"/api/infra-diagrams/{did}/articles", json={"article_id": art}, headers=h["r"]).status_code == 403
    other_company = client.portal.call(_make_company, PREFIX + "_other")
    foreign = client.portal.call(_make_article, other_company, "זר")
    assert client.post(f"/api/infra-diagrams/{did}/articles", json={"article_id": foreign}, headers=h["w"]).status_code == 400

    # unlink, and links disappear with the article
    assert client.delete(f"/api/infra-diagrams/{did}/articles/{art}", headers=h["w"]).status_code == 204
    assert client.get(f"/api/infra-diagrams/by-article/{art}", headers=h["r"]).json() == []
    client.post(f"/api/infra-diagrams/{did}/articles", json={"article_id": art}, headers=h["w"])
    client.portal.call(_delete_article, art)
    assert client.get(f"/api/infra-diagrams/{did}/articles", headers=h["r"]).json() == []
