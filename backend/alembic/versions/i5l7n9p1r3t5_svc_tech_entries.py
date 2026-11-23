"""«קריאות שירות»: the technicians' entries typed in Priority («תאריך HH:MM DD/MM/YY» … «בברכה,» + name) are replies, not the
customer's (owner 2026-11-23). The body parser took the word «תאריך» for a customer's name; the rows already read are fixed once:
kind «reply», the author from the last «בברכה,», the signature out of the text (nothing else is dropped), the header key with the
name (as `body.split` now gives it). Downgrade gives back the kind, the author «תאריך» and the signature (at the text's end).

Revision ID: i5l7n9p1r3t5
Revises: h4k6m8o0q2s4
Create Date: 2026-11-23
"""
import re

import sqlalchemy as sa
from alembic import op

revision = "i5l7n9p1r3t5"
down_revision = "h4k6m8o0q2s4"
branch_labels = None
depends_on = None

SIGN = re.compile(r"^בברכה\s*,?$")


def _fix(text):
    lines = (text or "").splitlines()
    idx = [i for i, ln in enumerate(lines) if SIGN.match(ln.strip())]
    if not idx:
        return None, text
    i = idx[-1]
    j = next((k for k in range(i + 1, len(lines)) if lines[k].strip()), None)
    if j is None:
        return None, text
    keep = "\n".join(lines[:i]).strip()
    tail = "\n".join(lines[j + 1:]).strip()
    return lines[j].strip()[:120], (keep + ("\n\n" + tail if tail else "")).strip()


def upgrade():
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, text, header_key FROM svc_messages WHERE author = 'תאריך' AND source = 'priority' AND kind = 'customer'")).all()
    for mid, text, header in rows:
        name, body = _fix(text)
        conn.execute(sa.text("UPDATE svc_messages SET kind = 'reply', author = :a, text = :t, header_key = :h WHERE id = :id"),
                     {"a": name, "t": body, "h": (f"{header} · {name}"[:255] if header and name else header), "id": mid})


def downgrade():
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, text, author, header_key FROM svc_messages WHERE kind = 'reply' AND source = 'priority' AND header_key LIKE 'תאריך %'")).all()
    for mid, text, author, header in rows:
        if author and header and header.endswith(" · " + author):
            header = header[: -len(" · " + author)]
            text = f"{text}\nבברכה,\n{author}"
        conn.execute(sa.text("UPDATE svc_messages SET kind = 'customer', author = 'תאריך', text = :t, header_key = :h WHERE id = :id"),
                     {"t": text, "h": header, "id": mid})
