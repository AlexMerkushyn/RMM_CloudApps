"""Domains overhaul (2026-10-11): score / main issue / company per domain, the daily digest, and a one-time clean-up:
the latest scans are re-scored with the new levels and the DNS / name changes that only blinked are deleted.

Revision ID: v4x6z8b0d2f4
Revises: u3w5y7a9c1e3
Create Date: 2026-10-11
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "v4x6z8b0d2f4"
down_revision = "u3w5y7a9c1e3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("domains", sa.Column("score", sa.Integer))
    op.add_column("domains", sa.Column("top_issue", sa.String(500)))
    op.add_column("domains", sa.Column("summary", JSONB))
    op.add_column("domains", sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")))
    op.create_index("ix_domains_company_id", "domains", ["company_id"])
    op.add_column("domains", sa.Column("company_suggestion", JSONB))
    op.add_column("domain_settings", sa.Column("digest_enabled", sa.Boolean, nullable=False, server_default="true"))
    op.add_column("domain_settings", sa.Column("digest_hour", sa.Integer, nullable=False, server_default="8"))
    op.add_column("domain_settings", sa.Column("digest_last_at", sa.DateTime))
    op.alter_column("domain_notification_logs", "domain_id", nullable=True)          # the digest has no single domain
    bind = op.get_bind()
    # changes that went both ways for the same record are the noise of the old diff
    bind.execute(sa.text("""
        DELETE FROM domain_changes c USING (
            SELECT domain_id, subject FROM domain_changes WHERE category IN ('dns', 'hosts')
            GROUP BY domain_id, subject HAVING count(DISTINCT kind) > 1) n
        WHERE c.domain_id = n.domain_id AND c.subject = n.subject AND c.category IN ('dns', 'hosts')"""))
    # the latest scan of every domain: findings with levels, score, health (pure functions of the stored report)
    from app.services.domain_intel.scanner import finish
    rows = bind.execute(sa.text("SELECT DISTINCT ON (domain_id) id, domain_id, result FROM domain_scans "
                                "WHERE result IS NOT NULL ORDER BY domain_id, started_at DESC")).all()
    reports = [(sid, did, result if isinstance(result, dict) else json.loads(result)) for sid, did, result in rows]
    probed = [r for _, _, r in reports if (r.get("mail") or {}).get("smtp")]
    dead = [r for r in probed if all(x.get("error") for x in r["mail"]["smtp"])]
    blocked = len(probed) >= 5 and len(dead) >= 0.7 * len(probed)    # nearly no MX answered anywhere: our port 25 is closed
    for sid, did, r in reports:
        if blocked and r in dead:
            r["mail"]["smtp"] = []
            r.setdefault("sources", {})["smtp"] = {"status": "blocked", "error": "יציאה בפורט 25 חסומה בשרת הפורטל — שרתי הדואר לא נבדקו"}
        try:
            r = finish(r)
        except Exception:
            continue
        bind.execute(sa.text("UPDATE domain_scans SET result = CAST(:r AS jsonb), health = :h, counts = CAST(:c AS jsonb) WHERE id = :id"),
                     {"r": json.dumps(r, ensure_ascii=False), "h": r["health"], "c": json.dumps(r["counts"]), "id": sid})
        bind.execute(sa.text("UPDATE domains SET health = :h, health_counts = CAST(:c AS jsonb), score = :s, top_issue = :t, "
                             "summary = CAST(:m AS jsonb) WHERE id = :d"),
                     {"h": r["health"], "c": json.dumps(r["counts"]), "s": r["score"], "t": r["top_issue"], "d": did,
                      "m": json.dumps(r["summary"])})


def downgrade() -> None:
    op.execute("DELETE FROM domain_notification_logs WHERE domain_id IS NULL")
    op.alter_column("domain_notification_logs", "domain_id", nullable=False)
    for c in ("digest_last_at", "digest_hour", "digest_enabled"):
        op.drop_column("domain_settings", c)
    op.drop_column("domains", "company_suggestion")
    op.drop_index("ix_domains_company_id", "domains")
    for c in ("company_id", "summary", "top_issue", "score"):
        op.drop_column("domains", c)
