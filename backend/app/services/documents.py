"""
«ספריית מסמכים» (owner 2026-10-27, docs/DOCUMENTS.md): what a document is when it leaves the library — an e-mail attachment
or a download. The original file goes out as it came while the text was not edited after the upload; once edited (or
for a document made in the portal) it goes out as a PDF built from the current text, so the recipient never gets stale content.
"""
import io
import mimetypes
import re
from typing import Optional

from bs4 import BeautifulSoup
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.models.documents import DocFile

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
IMAGE_EXT = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


class DocumentError(Exception):
    """A user-facing (Hebrew) reason."""


def safe_filename(name: str, ext: str) -> str:
    stem = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "").strip(" .") or "מסמך"
    return f"{stem[:120]}.{ext}"


def text_of(html: str) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(html or "", "html.parser").get_text(" ")).strip()


def guess_mime(filename: str, given: Optional[str] = None) -> str:
    if given and given != "application/octet-stream":
        return given[:120]
    return (mimetypes.guess_type(filename or "")[0] or "application/octet-stream")[:120]


def pdf_of(doc: DocFile) -> bytes:
    from app.utils.knowledge_utils import export_to_pdf
    try:
        return export_to_pdf(doc.title, doc.content or "").getvalue()
    except Exception as exc:
        raise DocumentError(f"יצירת ה-PDF נכשלה: {exc}") from exc


def uses_original(doc: DocFile) -> bool:
    """The original file is what leaves the library: a file-only document, or an upload whose text was not edited since."""
    has = bool(doc.orig_size)
    return has and (doc.kind == "file" or not doc.orig_stale)


async def attachment(db: AsyncSession, doc: DocFile) -> tuple[str, str, bytes]:
    """(file name, mime type, bytes) of the document as it is sent."""
    if uses_original(doc):
        await db.refresh(doc, attribute_names=["orig_data"])
        if doc.orig_data:
            return doc.orig_name or safe_filename(doc.title, "bin"), doc.orig_mime or "application/octet-stream", bytes(doc.orig_data)
    if doc.kind == "file":
        raise DocumentError(f"למסמך «{doc.title}» אין קובץ")
    data = await run_in_threadpool(pdf_of, doc)
    return safe_filename(doc.title, "pdf"), "application/pdf", data


def what_is_sent(doc: DocFile) -> str:
    """For the UI: «original» | «pdf»."""
    return "original" if uses_original(doc) else "pdf"
