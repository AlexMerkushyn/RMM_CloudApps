"""The profile photo of a user (owner 2026-10-22): an uploaded image → a centred square 160 px JPEG, kept as a small data
URI on the user (users.photo, ~5–15 KB) so the header and the lists show it without another request. Images only
(Pillow decodes it — anything else is refused), at most MAX_BYTES uploaded."""
import base64
import io

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024
SIZE = 160


class PhotoError(ValueError):
    pass


def to_data_uri(data: bytes) -> str:
    if not data:
        raise PhotoError("לא נבחר קובץ")
    if len(data) > MAX_BYTES:
        raise PhotoError("התמונה גדולה מדי (עד 8MB)")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise PhotoError("הקובץ אינו תמונה (JPG / PNG / GIF / WEBP)")
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, (SIZE, SIZE), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=84, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
