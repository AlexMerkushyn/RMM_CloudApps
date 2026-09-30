"""KMS full-text search: fill kms_articles.search_vector (it had no trigger, so /kms/search never found anything)

Revision ID: b6d8f0a2c4e6
Revises: a5c7e9b1d3f5
Create Date: 2026-09-30
"""
from alembic import op

revision = "b6d8f0a2c4e6"
down_revision = "a5c7e9b1d3f5"
branch_labels = None
depends_on = None


def upgrade():
    # Same weights as the company KB trigger (6c6d96a407b9) plus the tags; HTML tags are not indexed by the parser
    op.execute("""
        CREATE OR REPLACE FUNCTION kms_articles_search_vector_update() RETURNS trigger AS $$
        BEGIN
          new.search_vector :=
            setweight(to_tsvector('simple', coalesce(new.title, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(new.content, '')), 'B') ||
            setweight(to_tsvector('simple', coalesce(new.tags::text, '')), 'C');
          RETURN new;
        END
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_kms_article_search_vector_update
        BEFORE INSERT OR UPDATE OF title, content, tags ON kms_articles
        FOR EACH ROW EXECUTE FUNCTION kms_articles_search_vector_update();
    """)
    op.execute("""
        UPDATE kms_articles SET search_vector =
            setweight(to_tsvector('simple', coalesce(title, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(content, '')), 'B') ||
            setweight(to_tsvector('simple', coalesce(tags::text, '')), 'C');
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS trg_kms_article_search_vector_update ON kms_articles")
    op.execute("DROP FUNCTION IF EXISTS kms_articles_search_vector_update()")
