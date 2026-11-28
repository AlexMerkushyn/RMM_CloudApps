"""Mail2Priority: «שולחים שהמערכת מתעלמת מהם» (owner 2026-11-28)

- m2p_settings.ignored_senders: one address or «@domain» per line — their e-mails never open a ticket; a reply to an existing
  ticket still goes into it (services/mail2priority/ignore.py).

Revision ID: t7w9y1a3c5e7
Revises: s6v8x0z2b4d6
"""
import sqlalchemy as sa
from alembic import op

revision = "t7w9y1a3c5e7"
down_revision = "s6v8x0z2b4d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("m2p_settings", sa.Column("ignored_senders", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("m2p_settings", "ignored_senders")
