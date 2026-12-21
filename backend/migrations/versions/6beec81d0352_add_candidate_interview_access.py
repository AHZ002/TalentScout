"""Add per-session candidate access and expiration.

Revision ID: 6beec81d0352
Revises: c8e8e2f1523b
"""

import sqlalchemy as sa
from alembic import op

revision = "6beec81d0352"
down_revision = "c8e8e2f1523b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interview_sessions", sa.Column("candidate_token_digest", sa.String(64), nullable=True)
    )
    op.add_column(
        "interview_sessions",
        sa.Column("candidate_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("interview_sessions", "candidate_token_expires_at")
    op.drop_column("interview_sessions", "candidate_token_digest")
