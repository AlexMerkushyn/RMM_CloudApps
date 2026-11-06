"""Article images in the PDF export are read only from data/uploads (security audit 2026-11-06, L5)."""
import os

from app.utils import knowledge_utils as ku


def test_upload_path_stays_inside_uploads(tmp_path, monkeypatch):
    up = tmp_path / "data" / "uploads"
    up.mkdir(parents=True)
    (up / "a.png").write_bytes(b"x")
    (tmp_path / "secret.txt").write_text("s")
    monkeypatch.chdir(tmp_path)
    assert ku._upload_path("/static/a.png") == os.path.realpath(up / "a.png")
    assert ku._upload_path("/static/../../secret.txt") is None
    assert ku._upload_path("../../secret.txt") is None
    assert ku._upload_path("/static//etc/passwd") is None
    assert ku._upload_path("http://169.254.169.254/x.png") is None
    assert ku._upload_path("//evil/x.png") is None
    assert ku._upload_path("/static/missing.png") is None


def test_zip_bomb_is_refused_before_import():
    import io
    import zipfile

    import pytest

    from app.utils import kb_import
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * (60 * 1024 * 1024))
    assert len(buf.getvalue()) < 1024 * 1024
    with pytest.raises(kb_import.ImportFailed):
        kb_import._check_zip_bomb(buf.getvalue())
