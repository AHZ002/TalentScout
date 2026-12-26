"""Isolate guest jobs. Existing jobs remain owner-only."""

import sqlalchemy as sa
from alembic import op

revision = "b38a46c9a512"
down_revision = "6beec81d0352"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "guest_workspaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "guest_usage",
        sa.Column("bucket", sa.String(100), primary_key=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("used", sa.Integer(), nullable=False),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "workspace_id",
            sa.Uuid(),
            sa.ForeignKey("guest_workspaces.id", ondelete="CASCADE"),
            nullable=True,
            index=True,
        ),
    )
    op.alter_column("documents", "storage_path", nullable=True)
    # The browser must never bypass FastAPI via Supabase's Data API.
    op.execute("""
        DO $$
        DECLARE client_role text;
        BEGIN
            FOR client_role IN SELECT rolname FROM pg_roles
                WHERE rolname IN ('anon', 'authenticated')
            LOOP
                EXECUTE format('REVOKE ALL ON jobs, documents, document_chunks,
                    interview_sessions, guest_workspaces, guest_usage FROM %I', client_role);
            END LOOP;
        END $$;
    """)


def downgrade() -> None:
    # Never convert guest records into owner records on rollback.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM guest_workspaces) THEN
                RAISE EXCEPTION 'Wait for guest workspace cleanup before downgrade';
            END IF;
        END $$;
    """)
    op.alter_column("documents", "storage_path", nullable=False)
    op.drop_column("jobs", "workspace_id")
    op.drop_table("guest_usage")
    op.drop_table("guest_workspaces")
