"""pine_examples: vector extension + example library table (Phase 2)

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-04
"""

from alembic import op

from app.db.models import PineExample

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Create from the model so the generated fts column + GIN index match
    # exactly what the ORM declares.
    PineExample.__table__.create(bind=op.get_bind())


def downgrade() -> None:
    PineExample.__table__.drop(bind=op.get_bind())
    op.execute("DROP EXTENSION IF EXISTS vector")
