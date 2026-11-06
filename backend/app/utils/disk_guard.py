"""Uploads cannot fill the disk (security audit 2026-11-06, M7): a user with the lowest rights may upload files (KMS personal zone,
article images), so a free-space floor guards every upload and the KMS attachments have a per-user quota."""
import shutil
from pathlib import Path

from fastapi import HTTPException

MIN_FREE_BYTES = 2 * 1024 ** 3          # an upload is refused when less than this is free on the disk
KMS_USER_QUOTA = 2 * 1024 ** 3          # all attachments of one user in the personal zone


def ensure_free_space(path, incoming: int = 0) -> None:
    free = shutil.disk_usage(Path(path)).free
    if free - incoming < MIN_FREE_BYTES:
        raise HTTPException(status_code=507, detail="אין מספיק מקום פנוי בשרת להעלאה — פנו למנהל המערכת")
