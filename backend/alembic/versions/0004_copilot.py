"""copilot: trade_logs + analyses tables — Phase 4

Revision ID: 0004
Revises: 0003
Create Date: 2026-07-05
"""

from alembic import op

from app.db.models import Analysis, TradeLog

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # checkfirst: fresh clones already created these via the 0001 baseline's
    # create_all; existing databases get them here.
    TradeLog.__table__.create(bind=op.get_bind(), checkfirst=True)
    Analysis.__table__.create(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    Analysis.__table__.drop(bind=op.get_bind(), checkfirst=True)
    TradeLog.__table__.drop(bind=op.get_bind(), checkfirst=True)
