"""datasets: admit tick/L2 schema values (trades, book_l1) — Phase 3

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-05
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_CONSTRAINT = "datasets_data_schema_check"


def upgrade() -> None:
    op.drop_constraint(_CONSTRAINT, "datasets", type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        "datasets",
        "data_schema IN ('ohlcv','macro_series','filings','trades','book_l1')",
    )


def downgrade() -> None:
    op.drop_constraint(_CONSTRAINT, "datasets", type_="check")
    op.create_check_constraint(
        _CONSTRAINT,
        "datasets",
        "data_schema IN ('ohlcv','macro_series','filings')",
    )
