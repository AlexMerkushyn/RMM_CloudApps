"""
«ספריית מסמכים» (routers/documents.py, services/documents.py, docs/DOCUMENTS.md, owner 2026-10-27): folders and documents; a
file becomes editable text (Word / text) with the original kept, a picture becomes a document, anything else is kept as a file;
editing the text makes the original stale — then the attachment is a PDF of the text, otherwise the original as it came;
permission `documents` (read / write). Temporary users «rbactest_doc…».
"""
import io

import pytest
from sqlalchemy import delete, text

from app.core import security
from app.core.permissions import normalize_permissions
from app.db.session import AsyncSessionLocal
from app.models.documents import DocFile, DocFolder
from app.models.user import User
from app.models.user_group import UserGroup

PREFIX = "rbactest_doc"
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82")


async def _setup():
    async with AsyncSessionLocal() as db:
        tokens = {}
        for n, perms in (("writer", {"documents": "write"}), ("reader", {"documents": "read"}), ("none", {"portfolio.kb": "read"})):
            g = UserGroup(name=f"{PREFIX}_{n}", permissions=normalize_permissions(perms))
            db.add(g)
            await db.flush()
            u = User(username=f"{PREFIX}_{n}", email=f"{PREFIX}_{n}@example.com", full_name=n,
                     hashed_password=security.get_password_hash("Temp-Password-2026"), group_id=g.id)
            db.add(u)
            await db.flush()
            tokens[n] = {"Authorization": f"Bearer {security.create_user_token(u)}"}
        await db.commit()
        return tokens


async def _cleanup():
    async with AsyncSessionLocal() as db:
        await db.execute(delete(DocFile).where(DocFile.created_by.like(PREFIX + "%")))
        await db.execute(delete(DocFolder).where(DocFolder.name.like(PREFIX + "%")))
        await db.execute(delete(User).where(User.username.like(PREFIX + "%")))
        await db.execute(delete(UserGroup).where(UserGroup.name.like(PREFIX + "%")))
        await db.execute(text("DELETE FROM audit_logs WHERE user_name LIKE :p"), {"p": PREFIX + "%"})
        await db.commit()


@pytest.fixture(scope="module")
def ctx(app_client):
    try:
        app_client.portal.call(_cleanup)
        tokens = app_client.portal.call(_setup)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"database not available: {exc}")
    yield app_client, tokens
    app_client.portal.call(_cleanup)


def _docx(paragraph: str) -> bytes:
    import docx
    d = docx.Document()
    d.add_paragraph(paragraph)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def test_documents_library(ctx):
    client, h = ctx
    assert client.get("/api/documents/tree", headers=h["none"]).status_code == 403
    assert client.get("/api/documents/tree", headers=h["reader"]).status_code == 200
    assert client.post("/api/documents", headers=h["reader"], json={"title": "x"}).status_code == 403

    # folders: a tree, never a cycle; deleting a folder moves its content up
    top = client.post("/api/documents/folders", headers=h["writer"], json={"name": PREFIX + " top"}).json()
    sub = client.post("/api/documents/folders", headers=h["writer"], json={"name": PREFIX + " sub", "parent_id": top["id"]}).json()
    assert client.put(f"/api/documents/folders/{top['id']}", headers=h["writer"], json={"parent_id": sub["id"]}).status_code == 400

    # a Word file → editable text, the original kept, sent as it came
    up = client.post(f"/api/documents/upload?folder_id={sub['id']}", headers=h["writer"],
                     files={"file": ("מדריך לאתר.docx", _docx("שלום, זה מדריך"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert up.status_code == 200, up.text
    doc = up.json()
    assert doc["kind"] == "doc" and doc["has_original"] and not doc["orig_stale"] and doc["sent_as"] == "original" and doc["folder_id"] == sub["id"]
    full = client.get(f"/api/documents/{doc['id']}", headers=h["reader"]).json()
    assert "מדריך" in full["content"]
    sent = client.get(f"/api/documents/{doc['id']}/download", headers=h["reader"])
    assert sent.status_code == 200 and sent.content[:2] == b"PK"            # the .docx as it came

    # editing the text: the original is stale → a PDF of the current text goes out
    assert client.put(f"/api/documents/{doc['id']}", headers=h["reader"], json={"content": "<p>x</p>"}).status_code == 403
    edited = client.put(f"/api/documents/{doc['id']}", headers=h["writer"], json={"content": "<p>טקסט חדש לגמרי</p><script>alert(1)</script>"}).json()
    assert edited["orig_stale"] and edited["sent_as"] == "pdf" and "<script" not in edited["content"]
    pdf = client.get(f"/api/documents/{doc['id']}/download", headers=h["reader"])
    assert pdf.content[:4] == b"%PDF" and pdf.headers["content-type"] == "application/pdf"
    orig = client.get(f"/api/documents/{doc['id']}/download?as=original", headers=h["reader"])
    assert orig.content[:2] == b"PK"                                         # the original is still available

    # a plain text file, a picture, and a file that has no text at all
    txt = client.post("/api/documents/upload", headers=h["writer"], files={"file": ("notes.txt", "שורה ראשונה\nשורה שנייה".encode(), "text/plain")}).json()
    assert txt["kind"] == "doc" and txt["folder_id"] is None
    img = client.post("/api/documents/upload", headers=h["writer"], files={"file": ("logo.png", PNG, "image/png")}).json()
    assert img["kind"] == "doc" and "<img" in client.get(f"/api/documents/{img['id']}", headers=h["reader"]).json()["content"]
    zipf = client.post("/api/documents/upload", headers=h["writer"], files={"file": ("pack.zip", b"PK\x03\x04zip", "application/zip")}).json()
    assert zipf["kind"] == "file" and zipf["sent_as"] == "original"
    assert client.put(f"/api/documents/{zipf['id']}", headers=h["writer"], json={"content": "<p>x</p>"}).status_code == 422
    assert client.post("/api/documents/upload", headers=h["writer"], files={"file": ("empty.txt", b"", "text/plain")}).status_code == 422

    # a document made in the portal has no original: it is a PDF
    made = client.post("/api/documents", headers=h["writer"], json={"title": "מסמך מהפורטל", "content": "<p>שלום</p>"}).json()
    assert not made["has_original"] and made["sent_as"] == "pdf"
    assert client.get(f"/api/documents/{made['id']}/download?as=original", headers=h["reader"]).status_code == 422

    # search, move, reorder, rename
    assert any(x["id"] == made["id"] for x in client.get("/api/documents/search?q=מהפורטל", headers=h["reader"]).json())
    moved = client.put(f"/api/documents/{made['id']}", headers=h["writer"], json={"title": "שם חדש", "move": True, "folder_id": top["id"]}).json()
    assert moved["title"] == "שם חדש" and moved["folder_id"] == top["id"]
    assert client.put("/api/documents/reorder", headers=h["writer"],
                      json=[{"id": made["id"], "item_type": "article", "order": 5, "parent_id": None, "is_pinned": True}]).status_code == 200
    tree = client.get("/api/documents/tree", headers=h["reader"]).json()
    row = next(a for a in tree["articles"] if a["id"] == made["id"])
    assert row["is_pinned"] and row["folder_id"] is None and "content" not in row

    # replacing the file: the text is rebuilt and the original is current again
    rep = client.post(f"/api/documents/{doc['id']}/replace", headers=h["writer"],
                      files={"file": ("v2.docx", _docx("גרסה שנייה"), "application/octet-stream")}).json()
    assert not rep["orig_stale"] and "שנייה" in rep["content"] and rep["orig_name"] == "v2.docx"

    # deleting a folder moves its documents up; deleting a document removes it
    assert client.delete(f"/api/documents/folders/{sub['id']}", headers=h["reader"]).status_code == 403
    assert client.delete(f"/api/documents/folders/{sub['id']}", headers=h["writer"]).status_code == 200
    assert client.get(f"/api/documents/{doc['id']}", headers=h["reader"]).json()["folder_id"] == top["id"]
    for d in (doc, txt, img, zipf, made):
        assert client.delete(f"/api/documents/{d['id']}", headers=h["writer"]).status_code == 200
        assert client.get(f"/api/documents/{d['id']}", headers=h["reader"]).status_code == 404
    assert client.delete(f"/api/documents/folders/{top['id']}", headers=h["writer"]).status_code == 200


def test_pdf_with_damaged_text_layer_is_shown_as_pages(monkeypatch, tmp_path):
    """Owner's guide 2026-10-31: a designed PDF with a broken text layer came out as fragments; it is shown as page pictures."""
    from app.routers import documents as r
    from app.utils import kb_import, kb_pdf
    from app.utils.knowledge_utils import export_to_pdf
    pdf = export_to_pdf("t", "<p>hello</p>").getvalue()
    monkeypatch.setattr(r, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(kb_import, "import_document", lambda *a: kb_import.ImportResult(
        title="t", html="<p>junk</p>", warnings=["שכבת הטקסט ב-PDF פגומה ב-1 עמודים; הטקסט בעברית זוהה באמצעות OCR"]))
    res = r._import_file("guide.pdf", pdf)
    assert res.html.count("<img") == 1 and "junk" not in res.html and "פגומה" in res.warnings[0]
    monkeypatch.setattr(kb_import, "import_document", lambda *a: kb_import.ImportResult(title="t", html="<p>ok</p>"))
    assert r._import_file("guide.pdf", pdf).html == "<p>ok</p>"  # an intact PDF keeps its text
