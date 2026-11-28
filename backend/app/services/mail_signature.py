"""«חתימה למיילים» (owner 2026-11-28): the user's own signature in «הפרופיל שלי» — text lines and an optional picture — added
automatically to the e-mails the user sends through the portal: «שליחה כמייל ללקוח» and «עדכון ללקוח» in a ticket
(services/service_calls/notices.py) and «מייל לעובדים» (routers/employee_mail.py).

The picture is resized here (Pillow decodes it — anything else is refused) and goes into the e-mail as an inline attachment
(`cid:`) — mail programs block `data:` pictures; the browser preview uses a data URI. The text is plain: every line is escaped,
addresses / links / e-mails become links. No signature → the callers keep their former closing.
"""
import base64
import html
import io
import re
import uuid
from dataclasses import dataclass, field
from typing import Optional

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mail_signature import UserMailSignature
from app.services.domain_email_service import MailAttachment

TEXT_MAX = 2000
LINES_MAX = 20
UPLOAD_MAX = 5 * 1024 * 1024
BOX = (320, 160)                      # the largest picture in the e-mail (px)
STORED_MAX = 300 * 1024
PLACES = {"side": "לצד הטקסט", "above": "מעל הטקסט", "below": "מתחת לטקסט"}


class SignatureError(ValueError):
    pass


@dataclass
class Signature:
    html: str
    attachments: list = field(default_factory=list)


def clean_text(text: Optional[str]) -> str:
    lines = [ln.rstrip() for ln in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    if len(lines) > LINES_MAX:
        raise SignatureError(f"החתימה ארוכה מדי (עד {LINES_MAX} שורות)")
    out = "\n".join(lines)
    if len(out) > TEXT_MAX:
        raise SignatureError(f"החתימה ארוכה מדי (עד {TEXT_MAX} תווים)")
    return out


def image_bytes(data: bytes) -> tuple[bytes, str]:
    """An uploaded picture → (bytes, mime): at most BOX, PNG when it has transparency, otherwise JPEG."""
    if not data:
        raise SignatureError("לא נבחר קובץ")
    if len(data) > UPLOAD_MAX:
        raise SignatureError("התמונה גדולה מדי (עד 5MB)")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise SignatureError("הקובץ אינו תמונה (JPG / PNG / GIF / WEBP)")
    img = ImageOps.exif_transpose(img)
    alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    img = img.convert("RGBA" if alpha else "RGB")
    img.thumbnail(BOX, Image.LANCZOS)
    buf = io.BytesIO()
    if alpha:
        img.save(buf, "PNG", optimize=True)
        mime = "image/png"
    else:
        img.save(buf, "JPEG", quality=88, optimize=True)
        mime = "image/jpeg"
    out = buf.getvalue()
    if len(out) > STORED_MAX:
        raise SignatureError("התמונה מורכבת מדי — נסו תמונה פשוטה יותר")
    return out, mime


_LINK = re.compile(r"(https?://[^\s<>\"']+|www\.[^\s<>\"']+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)")


def _line(text: str) -> str:
    parts, last = [], 0
    for m in _LINK.finditer(text):
        parts.append(html.escape(text[last:m.start()]))
        v = m.group(0).rstrip(".,;)")
        href = f"mailto:{v}" if "@" in v and "://" not in v else (v if "://" in v else f"https://{v}")
        parts.append(f'<a href="{html.escape(href, quote=True)}" style="color:#1565c0" dir="ltr">{html.escape(v)}</a>')
        parts.append(html.escape(m.group(0)[len(v):]))
        last = m.end()
    parts.append(html.escape(text[last:]))
    return "".join(parts)


def _size(data: bytes) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:            # never fails the e-mail
        return BOX


def render(text: str, image: Optional[bytes], mime: Optional[str], place: str, src: Optional[str]) -> str:
    """The signature's HTML; `src` is the picture's address (`cid:…` in the e-mail, a data URI in the preview)."""
    txt = "<br>".join(_line(ln) for ln in (text or "").split("\n")) if (text or "").strip() else ""
    body = f'<div style="font-size:14px;line-height:1.5;color:#334155">{txt}</div>' if txt else ""
    pic = ""
    if image and src:
        w, h = _size(image)
        pic = f'<img src="{html.escape(src, quote=True)}" width="{w}" height="{h}" alt="" style="display:block;border:0;max-width:100%">'
    if pic and body and place == "side":
        inner = (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" dir="rtl"><tr>'
                 f'<td style="vertical-align:top;padding-left:14px">{pic}</td><td style="vertical-align:top">{body}</td></tr></table>')
    elif pic and body:
        inner = f'{pic}<div style="height:8px"></div>{body}' if place == "above" else f'{body}<div style="height:8px"></div>{pic}'
    else:
        inner = pic or body
    return f'<div dir="rtl" style="margin-top:18px;font-family:Arial,sans-serif" data-signature="1">{inner}</div>' if inner else ""


async def get(db: AsyncSession, user_id) -> Optional[UserMailSignature]:
    return await db.get(UserMailSignature, user_id) if user_id else None


def is_set(row: Optional[UserMailSignature]) -> bool:
    return bool(row and ((row.text or "").strip() or row.image))


async def for_mail(db: AsyncSession, user) -> Optional[Signature]:
    """The signature for an e-mail of `user` (None when the user has none — the caller keeps its own closing)."""
    row = await get(db, getattr(user, "id", None))
    if not is_set(row):
        return None
    atts, src = [], None
    if row.image:
        cid = f"sig-{uuid.uuid4().hex[:12]}@portal"
        src = f"cid:{cid}"
        atts.append(MailAttachment(filename="signature" + (".png" if row.image_mime == "image/png" else ".jpg"), content=row.image,
                                   mime_type=row.image_mime or "image/jpeg", content_id=cid))
    return Signature(render(row.text, row.image, row.image_mime, row.image_place, src), atts)


def data_uri(row: Optional[UserMailSignature]) -> Optional[str]:
    if not row or not row.image:
        return None
    return f"data:{row.image_mime or 'image/jpeg'};base64,{base64.b64encode(row.image).decode()}"


def out(row: Optional[UserMailSignature]) -> dict:
    """What «הפרופיל שלי» shows: the text, the picture (data URI), its place and the ready preview."""
    img = data_uri(row)
    return {"text": row.text if row else "", "image": img, "image_place": row.image_place if row else "side", "places": PLACES,
            "set": is_set(row), "preview": render(row.text, row.image, row.image_mime, row.image_place, img) if is_set(row) else ""}


async def _row(db: AsyncSession, user_id) -> UserMailSignature:
    row = await get(db, user_id)
    if row is None:
        row = UserMailSignature(user_id=user_id, text="", image_place="side")
        db.add(row)
    return row


async def save(db: AsyncSession, user_id, text: Optional[str], place: Optional[str]) -> UserMailSignature:
    row = await _row(db, user_id)
    if text is not None:
        row.text = clean_text(text)
    if place is not None:
        if place not in PLACES:
            raise SignatureError("מיקום תמונה לא מוכר")
        row.image_place = place
    return row


async def set_image(db: AsyncSession, user_id, data: bytes) -> UserMailSignature:
    row = await _row(db, user_id)
    row.image, row.image_mime = image_bytes(data)
    return row


async def remove_image(db: AsyncSession, user_id) -> UserMailSignature:
    row = await _row(db, user_id)
    row.image, row.image_mime = None, None
    return row
