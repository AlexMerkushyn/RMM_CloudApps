"""«עוזר קולי»: the owner's recordings of the fixed texts (voice_ai_prompts)

Revision ID: g6i8k0m2o4q6
Revises: f5h7j9l1n3p5
"""
import sqlalchemy as sa
from alembic import op

revision = "g6i8k0m2o4q6"
down_revision = "f5h7j9l1n3p5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "voice_ai_prompts",
        sa.Column("key", sa.String(30), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("pcm", sa.LargeBinary(), nullable=False),
        sa.Column("seconds", sa.Float(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_by", sa.String(255), nullable=True),
    )


def downgrade():
    op.drop_table("voice_ai_prompts")
